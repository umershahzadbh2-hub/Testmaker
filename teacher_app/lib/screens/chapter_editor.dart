import 'package:flutter/material.dart';

import '../models.dart';
import '../theme.dart';

/// Pages ka number: - / + button aur seedha likhna.
class PageStepper extends StatefulWidget {
  const PageStepper({
    super.key,
    required this.label,
    required this.value,
    required this.min,
    required this.max,
    required this.onChanged,
    this.enabled = true,
  });
  final String label;
  final int value;
  final int min;
  final int max;
  final ValueChanged<int> onChanged;
  final bool enabled;

  @override
  State<PageStepper> createState() => _PageStepperState();
}

class _PageStepperState extends State<PageStepper> {
  late final TextEditingController _c = TextEditingController(text: '${widget.value}');

  @override
  void didUpdateWidget(PageStepper old) {
    super.didUpdateWidget(old);
    if ((int.tryParse(_c.text.trim()) ?? 0) != widget.value) {
      _c.text = '${widget.value}';
      _c.selection = TextSelection.collapsed(offset: _c.text.length);
    }
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  void _step(int d) {
    final v = (widget.value + d).clamp(widget.min, widget.max);
    widget.onChanged(v);
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(widget.label, style: const TextStyle(color: AppColors.muted, fontSize: 13)),
        const SizedBox(height: 6),
        Row(
          children: [
            IconButton.outlined(
              onPressed: widget.enabled && widget.value > widget.min ? () => _step(-1) : null,
              icon: const Icon(Icons.remove),
            ),
            Expanded(
              child: TextField(
                controller: _c,
                enabled: widget.enabled,
                textAlign: TextAlign.center,
                keyboardType: TextInputType.number,
                onChanged: (t) => widget.onChanged(int.tryParse(t.trim()) ?? 0),
                decoration: const InputDecoration(contentPadding: EdgeInsets.symmetric(vertical: 12)),
              ),
            ),
            IconButton.outlined(
              onPressed: widget.enabled && widget.value < widget.max ? () => _step(1) : null,
              icon: const Icon(Icons.add),
            ),
          ],
        ),
      ],
    );
  }
}

/// Chapter add/edit ka sheet. [onSubmit] server (ya local list) ko save kare aur galti ka message
/// (ya kamyabi par null) lautaye; galti sheet mein hi dikhti hai.
Future<void> showChapterEditor(
  BuildContext context, {
  ChapterDraft? initial,
  required int totalPages,
  required List<ChapterDraft> others,
  required Future<String?> Function(ChapterDraft draft) onSubmit,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (_) => _ChapterEditor(initial: initial, totalPages: totalPages, others: others, onSubmit: onSubmit),
  );
}

class _ChapterEditor extends StatefulWidget {
  const _ChapterEditor({required this.initial, required this.totalPages, required this.others, required this.onSubmit});
  final ChapterDraft? initial;
  final int totalPages;
  final List<ChapterDraft> others;
  final Future<String?> Function(ChapterDraft draft) onSubmit;

  @override
  State<_ChapterEditor> createState() => _ChapterEditorState();
}

class _ChapterEditorState extends State<_ChapterEditor> {
  late final TextEditingController _title = TextEditingController(text: widget.initial?.title ?? '');
  late int _start;
  late int _end;
  bool _busy = false;
  bool _titleMissing = false;
  String? _serverError;

  @override
  void initState() {
    super.initState();
    final i = widget.initial;
    if (i != null) {
      _start = i.start;
      _end = i.end;
    } else {
      var next = 1;
      for (final o in widget.others) {
        if (o.end + 1 > next) next = o.end + 1;
      }
      _start = next.clamp(1, widget.totalPages < 1 ? 1 : widget.totalPages);
      _end = _start;
    }
  }

  @override
  void dispose() {
    _title.dispose();
    super.dispose();
  }

  /// Pages ki galti (server jaisi hi shartein), warna null.
  String? _rangeError() {
    final total = widget.totalPages;
    if (_start < 1 || _end > total) return 'Pages 1 se $total ke darmiyan hone chahiye.';
    if (_start > _end) return 'Shuru ka page, aakhri page se bara nahi ho sakta.';
    for (final o in widget.others) {
      if (_start <= o.end && _end >= o.start) {
        return 'Yeh pages pehle se "${o.title}" (pages ${o.start}-${o.end}) mein hain.';
      }
    }
    return null;
  }

  Future<void> _save() async {
    if (_title.text.trim().isEmpty) {
      setState(() => _titleMissing = true);
      return;
    }
    if (_rangeError() != null) return;
    setState(() {
      _busy = true;
      _serverError = null;
    });
    final err = await widget.onSubmit(ChapterDraft(id: widget.initial?.id, title: _title.text.trim(), start: _start, end: _end));
    if (!mounted) return;
    if (err == null) {
      Navigator.of(context).pop();
    } else {
      setState(() {
        _busy = false;
        _serverError = err;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final total = widget.totalPages;
    final rangeErr = _rangeError();
    final shown = _serverError ?? rangeErr;
    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
      child: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(widget.initial == null ? 'Naya chapter' : 'Chapter theek karein', style: Theme.of(context).textTheme.titleLarge),
              const SizedBox(height: 4),
              Text('Kitab ke kul pages: $total', style: const TextStyle(color: AppColors.muted)),
              const SizedBox(height: 14),
              TextField(
                controller: _title,
                enabled: !_busy,
                textInputAction: TextInputAction.done,
                onChanged: (_) {
                  if (_titleMissing) setState(() => _titleMissing = false);
                },
                decoration: InputDecoration(
                  labelText: 'Chapter ka naam',
                  errorText: _titleMissing ? 'Chapter ka naam likhein.' : null,
                ),
              ),
              const SizedBox(height: 14),
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: PageStepper(
                      label: 'Shuru ka page',
                      value: _start,
                      min: 1,
                      max: total < 1 ? 1 : total,
                      enabled: !_busy,
                      onChanged: (v) => setState(() {
                        _start = v;
                        _serverError = null;
                      }),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: PageStepper(
                      label: 'Aakhri page',
                      value: _end,
                      min: 1,
                      max: total < 1 ? 1 : total,
                      enabled: !_busy,
                      onChanged: (v) => setState(() {
                        _end = v;
                        _serverError = null;
                      }),
                    ),
                  ),
                ],
              ),
              if (shown != null) ...[
                const SizedBox(height: 10),
                Text(shown, style: const TextStyle(color: AppColors.danger)),
              ],
              const SizedBox(height: 18),
              FilledButton(
                onPressed: _busy || rangeErr != null ? null : _save,
                child: _busy
                    ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                    : const Text('Save karein'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
