import 'package:flutter/material.dart';

import '../format.dart';
import '../l10n.dart';
import '../models.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'job_screen.dart';
import 'paper_edit.dart';
import 'quick_paper.dart';
import 'upload_book.dart';

/// Home tab: dashboard ke numbers, chal rahe jobs, shortcuts.
class HomeTab extends StatefulWidget {
  const HomeTab({super.key, required this.onGoTab});
  final void Function(int index) onGoTab;

  @override
  State<HomeTab> createState() => _HomeTabState();
}

class _HomeTabState extends State<HomeTab> {
  late AppState _s;
  bool _started = false;
  Map<String, dynamic>? _data;
  String? _error;
  bool _loading = true;
  bool _offline = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      _s.libraryTick.addListener(_load);
      Future.microtask(_load);
    }
  }

  @override
  void dispose() {
    _s.libraryTick.removeListener(_load);
    super.dispose();
  }

  Future<void> _load() async {
    if (!mounted) return;
    setState(() {
      _error = null;
      if (_data == null) _loading = true;
    });
    try {
      final r = await _s.getCached('dashboard', 'dashboard/');
      if (!mounted) return;
      setState(() {
        _data = r.data;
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

  Future<void> _upload() async {
    final ok = await Navigator.of(context).push<bool>(MaterialPageRoute(builder: (_) => const UploadBookScreen()));
    if (ok == true) _s.libraryChanged();
  }

  Future<void> _openJob(JobBrief j) async {
    await Navigator.of(context).push<void>(MaterialPageRoute(builder: (_) => JobScreen(jobId: j.id, bookTitle: j.bookTitle)));
    if (mounted) _load();
  }

  @override
  Widget build(BuildContext context) {
    final d = _data;
    if (d == null) {
      if (_loading) {
        return ListView(
          physics: const NeverScrollableScrollPhysics(),
          padding: const EdgeInsets.all(16),
          children: const [
            SkeletonBox(height: 60),
            SizedBox(height: 12),
            SkeletonBox(height: 70),
            SizedBox(height: 12),
            SkeletonBox(height: 70),
            SizedBox(height: 12),
            SkeletonBox(height: 70),
          ],
        );
      }
      return ErrorState(message: _error ?? 'No data found.', onRetry: _load);
    }

    int n(String k) => asInt(d[k]);
    final running = ((d['running_jobs'] as List?) ?? const [])
        .map((e) => JobBrief.fromJson(Map<String, dynamic>.from(e as Map)))
        .toList();
    final recent = ((d['recent_papers'] as List?) ?? const []).map((e) => Map<String, dynamic>.from(e as Map)).toList();
    final left = d['jobs_left'];
    final maxJobs = asInt(d['max_jobs_per_day']);
    final quota = left == null ? 'No limit' : '${asInt(left)} / $maxJobs';
    final s = AppScope.of(context);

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
              Text(tr('Assalam o alaikum, ${s.name}', 'Hello, ${s.name}'), style: Theme.of(context).textTheme.titleLarge),
              Text(s.schoolName, style: const TextStyle(color: AppColors.muted)),
              const SizedBox(height: 14),
              if (_offline) ...[const OfflineBanner(), const SizedBox(height: 12)],
              if (_error != null) ...[OfflineBanner(message: _error!), const SizedBox(height: 12)],
              for (final b in [
                (Icons.bolt_rounded, 'Quick Paper', () {
                  Navigator.of(context).push<void>(MaterialPageRoute(builder: (_) => const QuickPaperScreen()));
                }),
                (Icons.auto_awesome_rounded, 'Make questions', () => widget.onGoTab(1)),
                (Icons.description_rounded, 'Papers', () => widget.onGoTab(3)),
              ])
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: FilledButton.icon(
                    onPressed: b.$3,
                    icon: Icon(b.$1, size: 26),
                    label: Text(b.$2, style: const TextStyle(fontSize: 18)),
                    style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(60)),
                  ),
                ),
              const SizedBox(height: 10),
              LayoutBuilder(builder: (context, c) {
                final cols = c.maxWidth >= 520 ? 3 : 2;
                const gap = 12.0;
                final w = (c.maxWidth - gap * (cols - 1)) / cols;
                Widget cell(Widget child) => SizedBox(width: w, child: child);
                return Wrap(
                  spacing: gap,
                  runSpacing: gap,
                  children: [
                    cell(StatCard(icon: Icons.menu_book_rounded, label: tr('Books'), value: '${n('books')}')),
                    cell(StatCard(
                        icon: Icons.check_circle_rounded, label: tr('Approved questions'), value: '${n('approved')}', color: AppColors.ok)),
                    cell(StatCard(
                        icon: Icons.rate_review_rounded, label: tr('Pending review'), value: '${n('pending')}', color: AppColors.orange)),
                    cell(StatCard(icon: Icons.description_rounded, label: tr('Papers'), value: '${n('papers')}')),
                    cell(StatCard(
                        icon: Icons.autorenew_rounded, label: tr('Running requests'), value: '${running.length}', color: AppColors.navyLight)),
                    cell(StatCard(icon: Icons.bolt_rounded, label: tr('Requests left today'), value: quota, color: AppColors.orange)),
                  ],
                );
              }),
              const SizedBox(height: 20),
              Text(tr('Shortcuts'), style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: 10),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  if (s.isAdmin)
                    ActionChip(
                      avatar: const Icon(Icons.upload_file_rounded, size: 18),
                      label: Text(tr('Upload book')),
                      onPressed: _upload,
                    ),
                  ActionChip(
                    avatar: const Icon(Icons.quiz_rounded, size: 18),
                    label: Text(tr('Questions')),
                    onPressed: () => widget.onGoTab(2),
                  ),
                ],
              ),
              const SizedBox(height: 20),
              Text(tr('Running requests'), style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: 10),
              if (running.isEmpty)
                AppCard(child: Text(tr('No request is running right now.'), style: const TextStyle(color: AppColors.muted)))
              else
                for (final j in running)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 10),
                    child: AppCard(
                      onTap: () => _openJob(j),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(j.bookTitle, style: Theme.of(context).textTheme.titleSmall),
                          const SizedBox(height: 8),
                          LinearProgressIndicator(
                            value: j.percent / 100,
                            minHeight: 8,
                            borderRadius: BorderRadius.circular(8),
                            color: AppColors.orange,
                            backgroundColor: AppColors.line,
                          ),
                          const SizedBox(height: 6),
                          Text(j.message.isEmpty ? '${j.percent}%' : '${j.percent}%  ${j.message}',
                              style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                        ],
                      ),
                    ),
                  ),
              if (recent.isNotEmpty) ...[
                const SizedBox(height: 10),
                Text(tr('Recent papers'), style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 10),
                for (final p in recent)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 10),
                    child: AppCard(
                      onTap: () => Navigator.of(context).push<void>(MaterialPageRoute(builder: (_) => PaperEditScreen(paperId: asInt(p['id'])))),
                      child: Row(
                        children: [
                          const Icon(Icons.description_outlined, color: AppColors.navy),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text('${p['title']}', style: Theme.of(context).textTheme.titleSmall),
                                Text(
                                  [if ((p['subject'] as String?)?.isNotEmpty ?? false) p['subject'], fmtDate(p['created'] as String?)]
                                      .join('  |  '),
                                  style: const TextStyle(color: AppColors.muted, fontSize: 13),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
              ],
              const SizedBox(height: 24),
            ],
          ),
        ),
      ),
    );
  }
}
