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
      _snack('Sawal save ho gaya.');
    }
  }

  Future<void> _delete() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Sawal hata dein?'),
        content: const Text('Ye sawal question bank se hamesha ke liye hat jayega (papers se bhi).'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Nahi')),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Haan, hata dein', style: TextStyle(color: AppColors.danger))),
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
        appBar: AppBar(title: const Text('Sawal')),
        body: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: [
                AppCard(child: QuestionView(q: q)),
                const SizedBox(height: 8),
                Text('Banane wala: @${q.owner}', style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                const SizedBox(height: 16),
                if (q.canEdit) ...[
                  FilledButton.icon(onPressed: _busy ? null : _edit, icon: const Icon(Icons.edit_outlined), label: const Text('Edit karein')),
                  const SizedBox(height: 10),
                  OutlinedButton.icon(
                    onPressed: _busy ? null : _toggleApprove,
                    icon: Icon(q.approved ? Icons.unpublished_outlined : Icons.check_circle_outline),
                    label: Text(q.approved ? 'Approve wapas lein' : 'Approve karein'),
                    style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48)),
                  ),
                  const SizedBox(height: 10),
                  OutlinedButton.icon(
                    onPressed: _busy ? null : _delete,
                    icon: const Icon(Icons.delete_outline),
                    label: const Text('Hata dein'),
                    style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48), foregroundColor: AppColors.danger),
                  ),
                ] else
                  const AppCard(
                    child: Row(
                      children: [
                        Icon(Icons.visibility_outlined, color: AppColors.muted),
                        SizedBox(width: 12),
                        Expanded(child: Text('Ye sawal kisi aur ka hai. Aap ise paper mein laga sakte hain, magar badal nahi sakte.', style: TextStyle(color: AppColors.muted))),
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
