import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../format.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';

/// School admin: teachers ki list, naya teacher (username + aarzi password), activate / deactivate.
class TeachersScreen extends StatefulWidget {
  const TeachersScreen({super.key});

  @override
  State<TeachersScreen> createState() => _TeachersScreenState();
}

class _TeachersScreenState extends State<TeachersScreen> {
  late AppState _s;
  bool _started = false;
  List<Map<String, dynamic>> _items = [];
  bool _loading = true;
  bool _offline = false;
  String? _error;
  final Set<int> _busy = {};

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      _load();
    }
  }

  Future<void> _load() async {
    try {
      final r = await _s.getCached('teachers', 'teachers/');
      if (!mounted) return;
      setState(() {
        _items = (r.data['teachers'] as List).map((e) => Map<String, dynamic>.from(e as Map)).toList();
        _offline = r.offline;
        _error = null;
        _loading = false;
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = errText(e);
          _loading = false;
        });
      }
    }
  }

  Future<void> _toggle(Map<String, dynamic> t) async {
    final id = asInt(t['id']);
    final active = t['is_active'] == true;
    final name = (t['name'] as String?) ?? '';
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(active ? 'Account band karein?' : 'Account dobara chalu karein?'),
        content: Text(active
            ? '$name login nahi kar sakega aur us ke phone par alert band ho jayenge. Us ka kaam (sawal, papers) mehfooz rehta hai.'
            : '$name dobara login kar sakega.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Nahi')),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(active ? 'Haan, band karein' : 'Haan, chalu karein')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    final messenger = ScaffoldMessenger.of(context);
    setState(() => _busy.add(id));
    try {
      await _s.api.post('teachers/$id/toggle/');
      await _load();
    } catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(errText(e))));
    } finally {
      if (mounted) setState(() => _busy.remove(id));
    }
  }

  Future<void> _add() async {
    final created = await showModalBottomSheet<Map<String, String>>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => _AddTeacherSheet(state: _s),
    );
    if (created == null || !mounted) return;
    await _load();
    if (!mounted) return;
    await showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        icon: const Icon(Icons.check_circle_rounded, color: AppColors.ok, size: 36),
        title: const Text('Teacher ka account ban gaya'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Yeh username aur aarzi password teacher ko de dein. Password yahan dobara nahi dikhega.'),
            const SizedBox(height: 12),
            SelectableText('Username: ${created['username']}\nPassword: ${created['password']}',
                style: const TextStyle(fontWeight: FontWeight.w600, height: 1.5)),
            const SizedBox(height: 8),
            const Text('Teacher ko pehli dafa login par password badalne ko kaha jayega.',
                style: TextStyle(color: AppColors.muted, fontSize: 12)),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () {
              Clipboard.setData(ClipboardData(text: 'Username: ${created['username']}\nPassword: ${created['password']}'));
              ScaffoldMessenger.of(ctx).showSnackBar(const SnackBar(content: Text('Copy ho gaya.')));
            },
            child: const Text('Copy'),
          ),
          FilledButton(onPressed: () => Navigator.pop(ctx), child: const Text('Theek hai')),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    Widget body;
    if (_loading) {
      body = ListView(
        padding: const EdgeInsets.all(16),
        children: const [SkeletonBox(height: 72), SizedBox(height: 10), SkeletonBox(height: 72), SizedBox(height: 10), SkeletonBox(height: 72)],
      );
    } else if (_error != null && _items.isEmpty) {
      body = ErrorState(message: _error!, onRetry: () {
        setState(() => _loading = true);
        _load();
      });
    } else {
      body = RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 96),
          children: [
            if (_offline) ...[const OfflineBanner(), const SizedBox(height: 12)],
            for (final t in _items) ...[_row(t), const SizedBox(height: 10)],
            if (_items.length <= 1)
              const Padding(
                padding: EdgeInsets.only(top: 12),
                child: Text('Abhi koi teacher nahi. "Naya teacher" dabayein.',
                    textAlign: TextAlign.center, style: TextStyle(color: AppColors.muted)),
              ),
          ],
        ),
      );
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Teachers')),
      body: body,
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _offline ? null : _add,
        icon: const Icon(Icons.person_add_alt_1_rounded),
        label: const Text('Naya teacher'),
      ),
    );
  }

  Widget _row(Map<String, dynamic> t) {
    final id = asInt(t['id']);
    final isAdmin = t['is_admin'] == true;
    final isMe = t['is_me'] == true;
    final active = t['is_active'] == true;
    final name = (t['name'] as String?) ?? '';
    return AppCard(
      child: Row(
        children: [
          CircleAvatar(
            backgroundColor: active ? AppColors.navy : AppColors.muted,
            child: Text((name.isEmpty ? '?' : String.fromCharCode(name.runes.first)).toUpperCase(),
                style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700)),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(isMe ? '$name (aap)' : name, style: Theme.of(context).textTheme.titleSmall),
                Text('@${t['username']}', style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                const SizedBox(height: 6),
                Wrap(spacing: 6, runSpacing: 4, children: [
                  _chip(isAdmin ? 'Admin' : 'Teacher', const Color(0xFFFFE3C7)),
                  if (!active) _chip('Band', const Color(0xFFFBE0E0)),
                  if (t['must_change_password'] == true) _chip('Aarzi password', const Color(0xFFE8EEF9)),
                ]),
              ],
            ),
          ),
          if (!isAdmin)
            _busy.contains(id)
                ? const SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2.5))
                : Switch(value: active, onChanged: _offline ? null : (_) => _toggle(t)),
        ],
      ),
    );
  }

  Widget _chip(String label, Color bg) => Chip(
        label: Text(label, style: const TextStyle(fontSize: 11)),
        visualDensity: VisualDensity.compact,
        padding: EdgeInsets.zero,
        backgroundColor: bg,
        side: BorderSide.none,
      );
}

/// Naya teacher: username, naam, aarzi password (khud likhein ya "Banayein").
class _AddTeacherSheet extends StatefulWidget {
  const _AddTeacherSheet({required this.state});
  final AppState state;

  @override
  State<_AddTeacherSheet> createState() => _AddTeacherSheetState();
}

class _AddTeacherSheetState extends State<_AddTeacherSheet> {
  final _user = TextEditingController();
  final _name = TextEditingController();
  final _pass = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _user.dispose();
    _name.dispose();
    _pass.dispose();
    super.dispose();
  }

  void _generate() {
    const lower = 'abcdefghijkmnpqrstuvwxyz';
    const upper = 'ABCDEFGHJKLMNPQRSTUVWXYZ';
    const digits = '23456789';
    final r = Random.secure();
    String pick(String from, int n) => List.generate(n, (_) => from[r.nextInt(from.length)]).join();
    final chars = (pick(upper, 2) + pick(lower, 5) + pick(digits, 3)).split('')..shuffle(r);
    setState(() => _pass.text = chars.join());
  }

  Future<void> _save() async {
    final user = _user.text.trim();
    final pass = _pass.text;
    if (user.isEmpty || pass.isEmpty) {
      setState(() => _error = 'Username aur aarzi password likhein.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.state.api.post('teachers/', body: {'username': user, 'first_name': _name.text.trim(), 'password': pass});
      if (mounted) Navigator.pop(context, {'username': user, 'password': pass});
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.fromLTRB(20, 4, 20, 20 + MediaQuery.of(context).viewInsets.bottom),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('Naya teacher', style: Theme.of(context).textTheme.titleLarge),
            const SizedBox(height: 14),
            TextField(
              controller: _user,
              enabled: !_busy,
              autocorrect: false,
              textInputAction: TextInputAction.next,
              decoration: const InputDecoration(labelText: 'Username', prefixIcon: Icon(Icons.person_outline)),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _name,
              enabled: !_busy,
              textCapitalization: TextCapitalization.words,
              textInputAction: TextInputAction.next,
              decoration: const InputDecoration(labelText: 'Teacher ka naam (optional)', prefixIcon: Icon(Icons.badge_outlined)),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _pass,
              enabled: !_busy,
              autocorrect: false,
              decoration: InputDecoration(
                labelText: 'Aarzi password',
                prefixIcon: const Icon(Icons.lock_outline),
                suffixIcon: TextButton(onPressed: _busy ? null : _generate, child: const Text('Banayein')),
              ),
            ),
            if (_error != null) ...[
              const SizedBox(height: 10),
              Text(_error!, style: const TextStyle(color: AppColors.danger)),
            ],
            const SizedBox(height: 16),
            FilledButton(
              onPressed: _busy ? null : _save,
              child: _busy
                  ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                  : const Text('Account banayein'),
            ),
          ],
        ),
      ),
    );
  }
}
