import 'dart:async';

import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'paper_edit.dart';
import 'review_screen.dart';

/// Job ka progress: har 3 second poll, app wapas khulne par foran refresh, Cancel, Retry.
class JobScreen extends StatefulWidget {
  const JobScreen({super.key, required this.jobId, this.bookTitle = ''});
  final int jobId;
  final String bookTitle;

  @override
  State<JobScreen> createState() => _JobScreenState();
}

class _JobScreenState extends State<JobScreen> with WidgetsBindingObserver {
  late AppState _s;
  bool _started = false;
  JobInfo? _job;
  String? _error; // pehli dafa load na ho paya
  String? _pollNote; // chalte chalte net gaya
  bool _busy = false; // start/cancel chal raha hai
  bool _polling = false;
  bool _paused = false;
  bool _wasActive = false;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      Future.microtask(_loadFull);
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _timer?.cancel();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      _paused = false;
      if (_job != null) {
        _poll(); // wapas aate hi jahan tha wahin se
        _schedule();
      }
    } else if (state == AppLifecycleState.paused) {
      _paused = true;
      _timer?.cancel(); // background mein battery/net na jale
    }
  }

  void _schedule() {
    _timer?.cancel();
    if (_paused) return;
    final j = _job;
    if (j == null || !j.active) return;
    _timer = Timer(const Duration(seconds: 3), () async {
      await _poll();
      if (mounted) _schedule();
    });
  }

  void _apply(JobInfo j) {
    if (_wasActive && !j.active) {
      _s.libraryChanged(); // Home/Books ke numbers naye hon
    }
    _wasActive = j.active;
    _job = j;
  }

  Future<void> _loadFull() async {
    setState(() => _error = null);
    try {
      final r = await _s.api.get('jobs/${widget.jobId}/');
      if (!mounted) return;
      setState(() {
        _apply(JobInfo.fromJson(Map<String, dynamic>.from(r['job'] as Map)));
        _pollNote = null;
      });
      _schedule();
    } catch (e) {
      if (!mounted) return;
      setState(() => _error = errText(e));
    }
  }

  Future<void> _poll() async {
    if (_polling || !mounted) return;
    _polling = true;
    try {
      final r = await _s.api.get('jobs/${widget.jobId}/status/');
      if (!mounted) return;
      setState(() {
        _apply(JobInfo.fromJson(r, old: _job));
        _pollNote = null;
      });
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.status == 404) {
        setState(() => _error = e.message);
      } else if (e.isNetwork) {
        setState(() => _pollNote = 'You are offline. The request keeps running on the server; we will show it again when you are back online.');
      } else {
        setState(() => _pollNote = e.message);
      }
    } finally {
      _polling = false;
    }
  }

  Future<void> _act(String what) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      final r = await _s.api.post('jobs/${widget.jobId}/$what/');
      if (!mounted) return;
      setState(() => _apply(JobInfo.fromJson(Map<String, dynamic>.from(r['job'] as Map), old: _job)));
      _schedule();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errText(e))));
        _poll(); // halat server se dobara parh lo (jaise 409)
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _quickFinish() async {
    if (_busy) return;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Make the paper?'),
        content: const Text('All remaining questions will be approved. Check the short and long answers first.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('No')),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Yes, make paper')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    setState(() => _busy = true);
    try {
      final r = await _s.api.post('jobs/${widget.jobId}/quick-finish/');
      if (!mounted) return;
      final id = asInt((r['paper'] as Map)['id']);
      _s.libraryChanged();
      await Navigator.of(context).push<void>(MaterialPageRoute(builder: (_) => PaperEditScreen(paperId: id)));
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errText(e))));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _confirmCancel() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Cancel this request?'),
        content: const Text('Questions already made will stay. The rest will not be made.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('No')),
          TextButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Yes, cancel', style: TextStyle(color: AppColors.danger)),
          ),
        ],
      ),
    );
    if (ok == true) _act('cancel');
  }

  Future<void> _review(JobInfo j) async {
    await Navigator.of(context).push<void>(MaterialPageRoute(
        builder: (_) => ReviewScreen(jobId: j.id, title: 'Review: ${widget.bookTitle.isNotEmpty ? widget.bookTitle : j.bookTitle}')));
    if (mounted) _poll();
  }

  Color _color(JobInfo j) {
    if (j.isDone) return AppColors.ok;
    if (j.isFailed) return AppColors.danger;
    if (j.isCancelled) return AppColors.muted;
    return AppColors.orange;
  }

  IconData _icon(JobInfo j) {
    if (j.isDone) return Icons.check_circle_rounded;
    if (j.isFailed) return Icons.error_rounded;
    if (j.isCancelled) return Icons.cancel_rounded;
    return Icons.auto_awesome_rounded;
  }

  String _countsLine(JobInfo j) {
    const names = {'MCQ': 'MCQ', 'SHORT': 'Short', 'LONG': 'Long'};
    final parts = <String>[];
    for (final k in const ['MCQ', 'SHORT', 'LONG']) {
      final n = j.counts[k] ?? 0;
      if (n > 0) parts.add('$n ${names[k]}');
    }
    return parts.join(' + ');
  }

  Widget _body(JobInfo j) {
    final c = _color(j);
    final title = widget.bookTitle.isNotEmpty ? widget.bookTitle : j.bookTitle;
    return RefreshIndicator(
      onRefresh: _loadFull,
      child: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.all(16),
            children: [
              if (_pollNote != null) ...[OfflineBanner(message: _pollNote!), const SizedBox(height: 12)],
              AppCard(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Icon(_icon(j), color: c, size: 28),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(jobStatusLabel(j.status), style: TextStyle(color: c, fontWeight: FontWeight.w700, fontSize: 18)),
                              Text(title, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(color: AppColors.muted)),
                            ],
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 18),
                    TweenAnimationBuilder<double>(
                      tween: Tween(begin: 0, end: (j.percent.clamp(0, 100)) / 100),
                      duration: const Duration(milliseconds: 400),
                      builder: (_, v, __) => LinearProgressIndicator(
                        value: j.active && j.percent == 0 && j.status == 'queued' ? null : v,
                        minHeight: 12,
                        borderRadius: BorderRadius.circular(8),
                        color: c,
                        backgroundColor: AppColors.line,
                      ),
                    ),
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        Text('${j.percent}%', style: const TextStyle(fontWeight: FontWeight.w700)),
                        const Spacer(),
                        if (j.total > 0) Text('Part ${j.done} / ${j.total}', style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                      ],
                    ),
                    if (j.message.isNotEmpty) ...[
                      const SizedBox(height: 10),
                      Text(j.message, style: TextStyle(color: j.isFailed ? AppColors.danger : AppColors.text)),
                    ],
                    const Divider(height: 28),
                    Row(
                      children: [
                        const Icon(Icons.quiz_outlined, size: 20, color: AppColors.navy),
                        const SizedBox(width: 10),
                        const Expanded(child: Text('Questions made so far')),
                        Text('${j.made}${j.totalQuestions > 0 ? ' / ${j.totalQuestions}' : ''}',
                            style: const TextStyle(fontWeight: FontWeight.w700)),
                      ],
                    ),
                    if (_countsLine(j).isNotEmpty) ...[
                      const SizedBox(height: 8),
                      Text('${_countsLine(j)}   |   total ${j.totalMarks} marks', style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                    ],
                    if (j.scopeLabels.isNotEmpty) ...[
                      const SizedBox(height: 4),
                      Text(j.scopeLabels.join(', '), maxLines: 3, overflow: TextOverflow.ellipsis,
                          style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                    ],
                  ],
                ),
              ),
              if (j.active) ...[
                const SizedBox(height: 10),
                const AppCard(
                  child: Row(
                    children: [
                      Icon(Icons.info_outline, size: 20, color: AppColors.navyLight),
                      SizedBox(width: 10),
                      Expanded(
                        child: Text('Your request is running on the server. You can close the app or go to another screen and check back here.',
                            style: TextStyle(fontSize: 13, color: AppColors.muted)),
                      ),
                    ],
                  ),
                ),
              ],
              const SizedBox(height: 16),
              if (j.canReview)
                FilledButton.icon(
                  onPressed: () => _review(j),
                  icon: const Icon(Icons.rate_review_rounded),
                  label: Text(j.active ? 'Review the ${j.made} questions so far' : 'Review (${j.made} questions)'),
                ),
              if (j.quick && !j.active && j.made > 0) ...[
                const SizedBox(height: 10),
                FilledButton.icon(
                  onPressed: _busy ? null : _quickFinish,
                  icon: const Icon(Icons.description_rounded),
                  label: const Text('Make paper'),
                ),
              ],
              if (j.canStart) ...[
                const SizedBox(height: 10),
                FilledButton.icon(
                  onPressed: _busy ? null : () => _act('start'),
                  icon: _busy
                      ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                      : const Icon(Icons.refresh_rounded),
                  label: Text(j.isFailed ? 'Retry (start again)' : 'Start'),
                ),
              ],
              if (j.canCancel) ...[
                const SizedBox(height: 10),
                OutlinedButton.icon(
                  onPressed: _busy ? null : _confirmCancel,
                  icon: const Icon(Icons.stop_circle_outlined),
                  label: const Text('Cancel'),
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
    final j = _job;
    Widget body;
    if (j != null) {
      body = _body(j);
    } else if (_error != null) {
      body = ErrorState(message: _error!, onRetry: _loadFull);
    } else {
      body = ListView(
        physics: const NeverScrollableScrollPhysics(),
        padding: const EdgeInsets.all(16),
        children: const [SkeletonBox(height: 260), SizedBox(height: 12), SkeletonBox(height: 56)],
      );
    }
    return Scaffold(appBar: AppBar(title: Text('Request #${widget.jobId}')), body: body);
  }
}
