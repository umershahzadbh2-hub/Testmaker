import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../theme.dart';
import 'chapter_editor.dart' show PageStepper;

/// Sawal theek karne ka sheet (MCQ mein 4 options + sahi jawab zaroori). [onSubmit] galti ka message
/// (ya kamyabi par null) lautata hai; galti sheet mein hi dikhti hai.
Future<void> showQuestionEditor(
  BuildContext context, {
  required Question question,
  required Future<String?> Function(Map<String, dynamic> body) onSubmit,
  bool showApprove = true,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (_) => _Editor(q: question, onSubmit: onSubmit, showApprove: showApprove),
  );
}

class _Editor extends StatefulWidget {
  const _Editor({required this.q, required this.onSubmit, required this.showApprove});
  final Question q;
  final Future<String?> Function(Map<String, dynamic> body) onSubmit;
  final bool showApprove;

  @override
  State<_Editor> createState() => _EditorState();
}

class _EditorState extends State<_Editor> {
  late final TextEditingController _text = TextEditingController(text: widget.q.text);
  late final TextEditingController _note = TextEditingController(text: widget.q.answerNote);
  late final Map<String, TextEditingController> _opt = {
    for (final k in const ['A', 'B', 'C', 'D']) k: TextEditingController(text: widget.q.options[k] ?? ''),
  };
  late String _correct = widget.q.correct;
  late int _marks = widget.q.marks < 1 ? 1 : widget.q.marks;
  late String _level = widget.q.difficulty;
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _text.dispose();
    _note.dispose();
    for (final c in _opt.values) {
      c.dispose();
    }
    super.dispose();
  }

  String? _validate() {
    if (_text.text.trim().isEmpty) return 'Sawal likhein.';
    if (_marks < 1) return 'Number (marks) 1 ya zyada hone chahiye.';
    if (widget.q.isMcq) {
      for (final k in const ['A', 'B', 'C', 'D']) {
        if (_opt[k]!.text.trim().isEmpty) return 'MCQ ke chaaron options (A, B, C, D) likhein.';
      }
      if (_correct.isEmpty) return 'Sahi jawab (A/B/C/D) chunein.';
    }
    return null;
  }

  Future<void> _save(bool approve) async {
    if (_busy) return;
    final v = _validate();
    if (v != null) {
      setState(() => _error = v);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final body = <String, dynamic>{
      'text': _text.text.trim(),
      'marks': _marks,
      'difficulty': _level,
      if (!widget.q.isMcq) 'answer_note': _note.text.trim(),
      if (widget.q.isMcq) ...{
        'options': {for (final e in _opt.entries) e.key: e.value.text.trim()},
        'correct': _correct,
        'answer_note': _note.text.trim(),
      },
      if (approve) 'approve': true,
    };
    final err = await widget.onSubmit(body);
    if (!mounted) return;
    if (err == null) {
      Navigator.of(context).pop();
    } else {
      setState(() {
        _busy = false;
        _error = err;
      });
    }
  }

  Widget _field(TextEditingController c, String label, {int lines = 1, String? prefix}) {
    final urdu = looksUrdu(c.text);
    return TextField(
      controller: c,
      enabled: !_busy,
      minLines: lines,
      maxLines: lines == 1 ? 1 : 8,
      textDirection: urdu ? TextDirection.rtl : null,
      style: urdu ? const TextStyle(fontFamily: 'Nastaleeq', fontSize: 18, height: 1.9) : null,
      decoration: InputDecoration(labelText: label, prefixText: prefix, alignLabelWithHint: true),
      onChanged: (_) => setState(() {}),
    );
  }

  @override
  Widget build(BuildContext context) {
    final q = widget.q;
    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.of(context).size.height * 0.9),
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text('Sawal theek karein (${qtypeLabel(q.qtype)})', style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: 14),
              _field(_text, 'Sawal', lines: 3),
              if (q.isMcq) ...[
                const SizedBox(height: 14),
                const Text('Options (sahi jawab par tick lagayein)', style: TextStyle(color: AppColors.muted, fontSize: 13)),
                for (final k in const ['A', 'B', 'C', 'D'])
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Row(
                      children: [
                        Radio<String>(
                          value: k,
                          groupValue: _correct,
                          onChanged: _busy ? null : (v) => setState(() => _correct = v ?? ''),
                        ),
                        Expanded(child: _field(_opt[k]!, 'Option $k')),
                      ],
                    ),
                  ),
              ],
              const SizedBox(height: 14),
              _field(_note, q.isMcq ? 'Wazahat (optional)' : 'Jawab / key points', lines: q.isMcq ? 2 : 4),
              const SizedBox(height: 14),
              PageStepper(label: 'Number (marks)', value: _marks, min: 1, max: 100, onChanged: (v) => setState(() => _marks = v), enabled: !_busy),
              const SizedBox(height: 14),
              const Text('Mushkil', style: TextStyle(color: AppColors.muted, fontSize: 13)),
              Wrap(
                spacing: 8,
                children: [
                  for (final l in const ['E', 'M', 'H'])
                    ChoiceChip(
                      label: Text(levelLabel(l)),
                      selected: _level == l,
                      selectedColor: const Color(0xFFFFE3C7),
                      onSelected: _busy ? null : (_) => setState(() => _level = l),
                    ),
                ],
              ),
              if (_error != null) ...[
                const SizedBox(height: 12),
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Icon(Icons.error_outline, size: 18, color: AppColors.danger),
                    const SizedBox(width: 8),
                    Expanded(child: Text(_error!, style: const TextStyle(color: AppColors.danger))),
                  ],
                ),
              ],
              const SizedBox(height: 16),
              if (widget.showApprove) ...[
                FilledButton(
                  onPressed: _busy ? null : () => _save(true),
                  child: Text(_busy ? 'Save ho raha hai...' : 'Save + Approve'),
                ),
                const SizedBox(height: 8),
              ],
              OutlinedButton(
                onPressed: _busy ? null : () => _save(false),
                style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48)),
                child: const Text('Sirf save'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
