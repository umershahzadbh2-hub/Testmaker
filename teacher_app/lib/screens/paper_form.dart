import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'paper_edit.dart';

/// Paper ki tafseel ka form. Teen surtein:
/// - naya paper khud (subjects ke sath): ban kar seedha Paper edit khulta hai
/// - job se (jobId): us job ke approved sawal paper mein aate hain
/// - maujooda paper ki tafseel badalna (paper): kamyabi par pop(true)
class PaperFormScreen extends StatefulWidget {
  const PaperFormScreen({super.key, this.subjects = const [], this.defaultSubjectId, this.jobId, this.jobTitle = '', this.paper, this.nApproved, this.approvedMarks, this.targetMarks});
  final List<Subject> subjects;
  final int? defaultSubjectId;
  final int? jobId;
  final String jobTitle;
  final PaperInfo? paper;
  final int? nApproved;
  final int? approvedMarks;
  final int? targetMarks;

  @override
  State<PaperFormScreen> createState() => _PaperFormScreenState();
}

class _PaperFormScreenState extends State<PaperFormScreen> {
  late AppState _s;
  bool _started = false;
  final _title = TextEditingController();
  final _exam = TextEditingController();
  final _class = TextEditingController();
  final _duration = TextEditingController();
  final _instr = TextEditingController();
  final _random = TextEditingController();
  int? _subject;
  String? _date; // YYYY-MM-DD
  bool _busy = false;
  String? _error;

  bool get _isEdit => widget.paper != null;
  bool get _fromJob => widget.jobId != null;

  @override
  void initState() {
    super.initState();
    final p = widget.paper;
    if (p != null) {
      _title.text = p.title;
      _exam.text = p.examName;
      _class.text = p.className;
      _duration.text = '${p.durationMinutes}';
      _instr.text = p.instructions;
      _subject = p.subjectId;
      _date = p.examDate;
    } else {
      _duration.text = _fromJob ? '60' : '30';
      if (_fromJob && widget.jobTitle.isNotEmpty) _title.text = '${widget.jobTitle} - Test';
      _subject = widget.defaultSubjectId ?? (widget.subjects.isNotEmpty ? widget.subjects.first.id : null);
    }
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
    for (final c in [_title, _exam, _class, _duration, _instr, _random]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _pickDate() async {
    final now = DateTime.now();
    final init = DateTime.tryParse(_date ?? '') ?? now;
    final d = await showDatePicker(
      context: context,
      initialDate: init,
      firstDate: DateTime(now.year - 1),
      lastDate: DateTime(now.year + 3),
    );
    if (d != null) {
      String two(int n) => n.toString().padLeft(2, '0');
      setState(() => _date = '${d.year}-${two(d.month)}-${two(d.day)}');
    }
  }

  Future<void> _save() async {
    final title = _title.text.trim();
    final mins = int.tryParse(_duration.text.trim());
    if (title.isEmpty) return setState(() => _error = 'Enter the paper name.');
    if (mins == null || mins < 1) return setState(() => _error = 'Enter a valid time in minutes.');
    if (!_fromJob && _subject == null) return setState(() => _error = 'Choose a subject.');
    final randomText = _random.text.trim();
    final random = randomText.isEmpty ? null : int.tryParse(randomText);
    if (randomText.isNotEmpty && (random == null || random < 1)) return setState(() => _error = 'Enter a valid number of random questions.');
    setState(() {
      _busy = true;
      _error = null;
    });
    final body = <String, dynamic>{
      'title': title,
      'exam_name': _exam.text.trim(),
      'class_name': _class.text.trim(),
      'exam_date': _date,
      'instructions': _instr.text.trim(),
      'duration_minutes': mins,
    };
    try {
      final api = _s.api;
      if (_isEdit) {
        body['subject'] = _subject;
        await api.put('papers/${widget.paper!.id}/', body: body);
        if (mounted) Navigator.of(context).pop(true);
        return;
      }
      Map<String, dynamic> r;
      if (_fromJob) {
        r = await api.post('jobs/${widget.jobId}/paper/', body: body);
      } else {
        body['subject'] = _subject;
        if (random != null) body['random_count'] = random;
        r = await api.post('papers/', body: body);
      }
      final id = asInt((r['paper'] as Map?)?['id']);
      _s.libraryChanged();
      if (!mounted) return;
      if (_fromJob && asInt(r['n_pending']) > 0) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('${asInt(r['n_pending'])} questions are still pending review and were not added to the paper.')));
      }
      await Navigator.of(context).pushReplacement<void, void>(MaterialPageRoute(builder: (_) => PaperEditScreen(paperId: id)));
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
    final heading = _isEdit ? 'Paper details' : (_fromJob ? 'Paper from request' : 'New paper');
    return Scaffold(
      appBar: AppBar(title: Text(heading)),
      body: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 560),
          child: ListView(
            padding: const EdgeInsets.all(16),
            children: [
              if (_fromJob && widget.nApproved != null)
                Padding(
                  padding: const EdgeInsets.only(bottom: 12),
                  child: AppCard(
                    child: Text(
                      '${widget.nApproved} approved questions, ${widget.approvedMarks ?? 0} marks'
                      '${widget.targetMarks != null ? ' (target ${widget.targetMarks})' : ''}. Only approved questions go into a paper.',
                      style: const TextStyle(color: AppColors.muted),
                    ),
                  ),
                ),
              TextField(
                controller: _title,
                textCapitalization: TextCapitalization.sentences,
                decoration: const InputDecoration(labelText: 'Paper name'),
              ),
              const SizedBox(height: 12),
              TextField(controller: _exam, decoration: const InputDecoration(labelText: 'Exam / Term (optional)', hintText: 'Mid Term, Monthly Test')),
              const SizedBox(height: 12),
              TextField(controller: _class, decoration: const InputDecoration(labelText: 'Class / Section (optional)', hintText: 'Class 5 - A')),
              const SizedBox(height: 12),
              if (!_fromJob && widget.subjects.isNotEmpty) ...[
                DropdownButtonFormField<int>(
                  value: widget.subjects.any((s) => s.id == _subject) ? _subject : null,
                  decoration: const InputDecoration(labelText: 'Subject'),
                  items: [for (final s in widget.subjects) DropdownMenuItem(value: s.id, child: Text(s.name))],
                  onChanged: (v) => setState(() => _subject = v),
                ),
                const SizedBox(height: 12),
              ],
              Row(
                children: [
                  Expanded(
                    child: InkWell(
                      onTap: _pickDate,
                      borderRadius: BorderRadius.circular(12),
                      child: InputDecorator(
                        decoration: InputDecoration(
                          labelText: 'Date (optional)',
                          suffixIcon: (_date == null)
                              ? const Icon(Icons.event_rounded)
                              : IconButton(icon: const Icon(Icons.close), onPressed: () => setState(() => _date = null)),
                        ),
                        child: Text(_date == null ? 'Choose' : fmtDate(_date)),
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  SizedBox(
                    width: 130,
                    child: TextField(
                      controller: _duration,
                      keyboardType: TextInputType.number,
                      decoration: const InputDecoration(labelText: 'Time (min)'),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              TextField(controller: _instr, minLines: 2, maxLines: 5, decoration: const InputDecoration(labelText: 'Instructions (optional)')),
              if (!_isEdit && !_fromJob) ...[
                const SizedBox(height: 12),
                TextField(
                  controller: _random,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'Random questions (optional)',
                    helperText: 'Leave empty to create an empty paper, then choose the questions yourself.',
                    helperMaxLines: 2,
                  ),
                ),
              ],
              if (_error != null) ...[
                const SizedBox(height: 12),
                Text(_error!, style: const TextStyle(color: AppColors.danger)),
              ],
              const SizedBox(height: 20),
              FilledButton(
                onPressed: _busy ? null : _save,
                style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
                child: _busy
                    ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                    : Text(_isEdit ? 'Save' : 'Make paper'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
