import 'package:flutter/material.dart';

import '../format.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';
import 'job_screen.dart';

/// Quick Paper: book aur total marks chunein, baqi server tay karta hai.
class QuickPaperScreen extends StatefulWidget {
  const QuickPaperScreen({super.key});

  @override
  State<QuickPaperScreen> createState() => _QuickPaperScreenState();
}

class _QuickPaperScreenState extends State<QuickPaperScreen> {
  late AppState _s;
  bool _started = false;
  bool _loading = true;
  bool _busy = false;
  String? _error;
  List<Map<String, dynamic>> _books = const [];
  List<int> _presets = const [];
  int? _book;
  final _marks = TextEditingController(text: '50');
  String _language = 'same';
  String _difficulty = 'mixed';

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      Future.microtask(_load);
    }
  }

  @override
  void dispose() {
    _marks.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final r = await _s.api.get('quick/');
      if (!mounted) return;
      final d = (r['defaults'] as Map?) ?? const {};
      setState(() {
        _books = [for (final e in (r['books'] as List?) ?? const []) Map<String, dynamic>.from(e as Map)];
        _presets = [for (final e in (r['presets'] as List?) ?? const []) asInt(e)];
        if (_books.length == 1) _book = asInt(_books.first['id']);
        if (asInt(d['total_marks']) > 0) _marks.text = '${asInt(d['total_marks'])}';
        _language = (d['language'] as String?) ?? _language;
        _difficulty = (d['difficulty'] as String?) ?? _difficulty;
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

  void _say(String m) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));

  Future<void> _submit() async {
    if (_busy) return;
    final marks = int.tryParse(_marks.text.trim());
    if (_book == null) return _say('Choose a book.');
    if (marks == null) return _say('Enter the total marks.');
    setState(() => _busy = true);
    try {
      final r = await _s.api.post('quick/', body: {
        'book': _book,
        'total_marks': marks,
        'language': _language,
        'difficulty': _difficulty,
      });
      if (!mounted) return;
      final job = Map<String, dynamic>.from(r['job'] as Map);
      _s.libraryChanged();
      Navigator.of(context).pushReplacement(MaterialPageRoute<void>(builder: (_) => JobScreen(jobId: asInt(job['id']))));
    } catch (e) {
      if (!mounted) return;
      setState(() => _busy = false);
      _say(errText(e));
    }
  }

  Widget _pick(String label, String value, Map<String, String> items, ValueChanged<String> onChanged) {
    return DropdownButtonFormField<String>(
      value: items.containsKey(value) ? value : items.keys.first,
      decoration: InputDecoration(labelText: label),
      items: [for (final e in items.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
      onChanged: (v) => onChanged(v ?? value),
    );
  }

  @override
  Widget build(BuildContext context) {
    Widget body;
    if (_loading) {
      body = const Center(child: CircularProgressIndicator());
    } else if (_error != null) {
      body = ErrorState(message: _error!, onRetry: _load);
    } else if (_books.isEmpty) {
      body = const EmptyState(icon: Icons.menu_book_outlined, title: 'No books yet', message: 'Your school admin needs to upload a book first.');
    } else {
      body = ListView(
        padding: const EdgeInsets.all(16),
        children: [
          DropdownButtonFormField<int>(
            value: _book,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Book'),
            items: [
              for (final b in _books)
                DropdownMenuItem(value: asInt(b['id']), child: Text('${b['title']} (${b['subject']})', overflow: TextOverflow.ellipsis)),
            ],
            onChanged: (v) => setState(() => _book = v),
          ),
          const SizedBox(height: 16),
          TextField(controller: _marks, keyboardType: TextInputType.number, decoration: const InputDecoration(labelText: 'Total marks')),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            children: [
              for (final m in _presets) ActionChip(label: Text('$m'), onPressed: () => setState(() => _marks.text = '$m')),
            ],
          ),
          const SizedBox(height: 16),
          _pick('Question language', _language, const {'same': 'Same as book', 'urdu': 'Urdu', 'english': 'English'},
              (v) => setState(() => _language = v)),
          const SizedBox(height: 16),
          _pick('Difficulty', _difficulty, const {'mixed': 'Mixed', 'easy': 'Easy', 'medium': 'Medium', 'hard': 'Hard'},
              (v) => setState(() => _difficulty = v)),
          const SizedBox(height: 24),
          FilledButton.icon(
            onPressed: _busy ? null : _submit,
            icon: const Icon(Icons.bolt_rounded),
            label: Text(_busy ? 'Starting...' : 'Make questions'),
          ),
        ],
      );
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Quick Paper', style: TextStyle(fontWeight: FontWeight.w700)), backgroundColor: AppColors.card),
      body: body,
    );
  }
}
