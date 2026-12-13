import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/app_state.dart';
import '../theme.dart';
import 'chapter_editor.dart' show PageStepper;

/// Khud sawal likhna (initial null) ya bank ka sawal theek karna. Kamyabi par pop(Question).
class QuestionFormScreen extends StatefulWidget {
  const QuestionFormScreen({super.key, this.initial, required this.subjects, this.defaultSubjectId});
  final Question? initial;
  final List<Subject> subjects;
  final int? defaultSubjectId;

  @override
  State<QuestionFormScreen> createState() => _QuestionFormScreenState();
}

class _QuestionFormScreenState extends State<QuestionFormScreen> {
  late AppState _s;
  bool _started = false;
  late final TextEditingController _text = TextEditingController(text: widget.initial?.text ?? '');
  late final TextEditingController _note = TextEditingController(text: widget.initial?.answerNote ?? '');
  late final Map<String, TextEditingController> _opt = {
    for (final k in const ['A', 'B', 'C', 'D']) k: TextEditingController(text: widget.initial?.options[k] ?? ''),
  };
  late int _subject;
  late String _qtype = widget.initial?.qtype ?? 'MCQ';
  late String _correct = widget.initial?.correct ?? '';
  late int _marks = (widget.initial?.marks ?? 1) < 1 ? 1 : (widget.initial?.marks ?? 1);
  late String _level = widget.initial?.difficulty ?? 'M';
  late bool _approved = widget.initial?.approved ?? true;
  bool _busy = false;
  String? _error;

  bool get _isNew => widget.initial == null;
  bool get _mcq => _qtype == 'MCQ';

  @override
  void initState() {
    super.initState();
    final want = widget.initial?.subjectId ?? widget.defaultSubjectId;
    _subject = widget.subjects.any((s) => s.id == want) ? want! : widget.subjects.first.id;
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
    }
  }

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
    if (_mcq) {
      if (_opt['A']!.text.trim().isEmpty || _opt['B']!.text.trim().isEmpty) return 'MCQ mein kam az kam option A aur B likhein.';
      if (_correct.isEmpty) return 'Sahi jawab (A/B/C/D) chunein.';
      if (_opt[_correct]!.text.trim().isEmpty) return 'Sahi jawab wala option khali hai.';
    }
    return null;
  }

  Future<void> _save() async {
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
      'bank': true,
      'subject': _subject,
      'qtype': _qtype,
      'text': _text.text.trim(),
      'marks': _marks,
      'difficulty': _level,
      'answer_note': _note.text.trim(),
      'approved': _approved,
      if (_mcq) 'options': {for (final e in _opt.entries) e.key: e.value.text.trim()},
      if (_mcq) 'correct': _correct,
    };
    try {
      final r = _isNew
          ? await _s.api.post('questions/', body: body)
          : await _s.api.put('questions/${widget.initial!.id}/', body: body);
      if (!mounted) return;
      Navigator.of(context).pop(Question.fromJson(Map<String, dynamic>.from(r['question'] as Map)));
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = errText(e);
      });
    }
  }

  Widget _field(TextEditingController c, String label, {int lines = 1}) {
    final urdu = looksUrdu(c.text);
    return TextField(
      controller: c,
      enabled: !_busy,
      minLines: lines,
      maxLines: lines == 1 ? 1 : 8,
      textDirection: urdu ? TextDirection.rtl : null,
      style: urdu ? const TextStyle(fontFamily: 'Nastaleeq', fontSize: 18, height: 1.9) : null,
      decoration: InputDecoration(labelText: label, alignLabelWithHint: true),
      onChanged: (_) => setState(() {}),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(_isNew ? 'Naya sawal' : 'Sawal theek karein')),
      body: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: ListView(
            padding: const EdgeInsets.all(16),
            keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
            children: [
              DropdownButtonFormField<int>(
                value: _subject,
                decoration: const InputDecoration(labelText: 'Subject'),
                items: [for (final s in widget.subjects) DropdownMenuItem(value: s.id, child: Text(s.name, overflow: TextOverflow.ellipsis))],
                onChanged: _busy ? null : (v) => setState(() => _subject = v ?? _subject),
              ),
              const SizedBox(height: 14),
              const Text('Sawal ki qisam', style: TextStyle(color: AppColors.muted, fontSize: 13)),
              const SizedBox(height: 6),
              Wrap(
                spacing: 8,
                children: [
                  for (final t in const [['MCQ', 'MCQ'], ['SHORT', 'Short'], ['LONG', 'Long']])
                    ChoiceChip(
                      label: Text(t[1]),
                      selected: _qtype == t[0],
                      selectedColor: const Color(0xFFFFE3C7),
                      onSelected: _busy ? null : (_) => setState(() => _qtype = t[0]),
                    ),
                ],
              ),
              const SizedBox(height: 14),
              _field(_text, 'Sawal', lines: 3),
              if (_mcq) ...[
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
              _field(_note, _mcq ? 'Wazahat (optional)' : 'Jawab / key points', lines: _mcq ? 2 : 4),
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
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                value: _approved,
                onChanged: _busy ? null : (v) => setState(() => _approved = v),
                title: const Text('Approved (paper mein lag sakta hai)'),
              ),
              if (_error != null) ...[
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Icon(Icons.error_outline, size: 18, color: AppColors.danger),
                    const SizedBox(width: 8),
                    Expanded(child: Text(_error!, style: const TextStyle(color: AppColors.danger))),
                  ],
                ),
                const SizedBox(height: 12),
              ],
              FilledButton(onPressed: _busy ? null : _save, child: Text(_busy ? 'Save ho raha hai...' : 'Save karein')),
              const SizedBox(height: 24),
            ],
          ),
        ),
      ),
    );
  }
}
