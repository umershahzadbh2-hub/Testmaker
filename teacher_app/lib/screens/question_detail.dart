import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'question_form.dart';
import 'question_view.dart';

/// Bank ka ek sawal. Apna (admin: sab) ho to edit/approve/delete; doosre ka sirf dekhna.
/// Kuch badalne par pop(true).
class QuestionDetailScreen extends StatefulWidget {
  const QuestionDetailScreen({super.key, required this.question, required this.subjects});
  final Question question;
  final List<Subject> subjects;

  @override
  State<QuestionDetailScreen> createState() => _QuestionDetailScreenState();
}

class _QuestionDetailScreenState extends State<QuestionDetailScreen> {
  late AppState _s;
  bool _started = false;
  late Question _q = widget.question;
  bool _busy = false;
  bool _changed = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
    }
  }

  void _snack(String m) {
    if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));
  }

  Future<void> _toggleApprove() async {
    setState(() => _busy = true);
    try {
      final r = await _s.api.post('questions/${_q.id}/approve/', body: {'approved': !_q.approved});
      if (!mounted) return;
      setState(() {
        _q = Question.fromJson(Map<String, dynamic>.from(r['question'] as Map));
        _changed = true;
      });
    } catch (e) {
      _snack(errText(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _edit() async {
    final fresh = await Navigator.of(context).push<Question>(MaterialPageRoute(
        builder: (_) => QuestionFormScreen(initial: _q, subjects: widget.subjects)));
    if (fresh != null && mounted) {
      setState(() {
        _q = fresh;
        _changed = true;
      });
      _snack('Question saved.');
    }
  }

  Future<void> _delete() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete question?'),
        content: const Text('This question will be deleted from the question bank forever (and from papers too).'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('No')),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Yes, delete', style: TextStyle(color: AppColors.danger))),
        ],
      ),
    );
    if (ok != true) return;
    setState(() => _busy = true);
    try {
      await _s.api.delete('questions/${_q.id}/');
      if (mounted) Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) setState(() => _busy = false);
      _snack(errText(e));
    }
  }

  @override
  Widget build(BuildContext context) {
    final q = _q;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) Navigator.of(context).pop(_changed);
      },
      child: Scaffold(
        appBar: AppBar(title: const Text('Questions')),
        body: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: [
                AppCard(child: QuestionView(q: q)),
                const SizedBox(height: 8),
                Text('Created by: @${q.owner}', style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                const SizedBox(height: 16),
                if (q.canEdit) ...[
                  FilledButton.icon(onPressed: _busy ? null : _edit, icon: const Icon(Icons.edit_outlined), label: const Text('Edit')),
                  const SizedBox(height: 10),
                  OutlinedButton.icon(
                    onPressed: _busy ? null : _toggleApprove,
                    icon: Icon(q.approved ? Icons.unpublished_outlined : Icons.check_circle_outline),
                    label: Text(q.approved ? 'Withdraw approval' : 'Approve'),
                    style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48)),
                  ),
                  const SizedBox(height: 10),
                  OutlinedButton.icon(
                    onPressed: _busy ? null : _delete,
                    icon: const Icon(Icons.delete_outline),
                    label: const Text('Delete'),
                    style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48), foregroundColor: AppColors.danger),
                  ),
                ] else
                  const AppCard(
                    child: Row(
                      children: [
                        Icon(Icons.visibility_outlined, color: AppColors.muted),
                        SizedBox(width: 12),
                        Expanded(child: Text('This question belongs to someone else. You can add it to a paper but cannot change it.', style: TextStyle(color: AppColors.muted))),
                      ],
                    ),
                  ),
                const SizedBox(height: 24),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
