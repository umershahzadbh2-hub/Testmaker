import 'package:flutter/material.dart';
import 'main.dart';
import 'theme.dart';
import 'widgets.dart';

class Chapters extends StatefulWidget {
  const Chapters(this.book, {super.key});
  final Map book;
  @override
  State<Chapters> createState() => _ChaptersState();
}

class _ChaptersState extends State<Chapters> {
  List? items;
  bool busy = false;
  String get base => 'teacher/books/${widget.book['id']}/chapters/';

  @override
  void initState() {
    super.initState();
    run(() => api(base));
  }

  Future<void> run(Future<Map<String, dynamic>> Function() call) async {
    setState(() => busy = true);
    try {
      final d = await call();
      if (mounted) setState(() => items = d['chapters']);
    } catch (e) {
      say(e);
    }
    if (mounted) setState(() => busy = false);
  }

  Future<void> edit([Map? c]) async {
    final v = await ask(context, c == null ? 'Add chapter' : 'Edit chapter', ['Title', 'Start page', 'End page'],
        c == null ? null : [c['title'], '${c['start_page']}', '${c['end_page']}']);
    if (v == null) return;
    final body = {'title': v[0], 'start_page': v[1], 'end_page': v[2]};
    run(() => c == null ? api(base, body) : api('$base${c['id']}/', body, 'PUT'));
  }

  Future<void> remove(Map c) async {
    if (await confirm(context, 'Delete chapter?', message: c['title'], action: 'Delete', danger: true)) {
      run(() => api('$base${c['id']}/', null, 'DELETE'));
    }
  }

  Future<void> detect() async {
    final v = await ask(context, 'Auto-detect chapters', ['Contents page number'], ['1']);
    if (v == null || !mounted) return;
    setState(() => busy = true);
    try {
      final d = await api('${base}detect/', {'first_page': v[0]}, 'POST', 120);
      final found = d['chapters'] as List;
      if (!mounted) return;
      if (found.isEmpty) {
        say('No chapters found. Add them yourself.');
      } else {
        final preview = found.map((c) => '${c['title']} (${c['start_page']}-${c['end_page']})').join('\n');
        final ok = await confirm(context, 'Replace all chapters?', message: preview, action: 'Replace');
        if (ok) await run(() => api('${base}replace/', {'chapters': found}));
      }
    } catch (e) {
      say(e);
    }
    if (mounted) setState(() => busy = false);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text('${widget.book['title']} (${widget.book['pages']} pages)'), actions: [
          IconButton(onPressed: busy ? null : detect, icon: const Icon(Icons.auto_awesome), tooltip: 'Auto-detect'),
        ]),
        floatingActionButton: FloatingActionButton.extended(
            onPressed: busy ? null : edit, icon: const Icon(Icons.add), label: const Text('Add chapter')),
        body: Column(children: [
          if (busy) const LinearProgressIndicator(),
          Expanded(
              child: !busy && (items ?? []).isEmpty
                  ? const Message('No chapters yet. Add one or use auto-detect.')
                  : ListView(padding: const EdgeInsets.fromLTRB(14, 14, 14, 90), children: [
                      for (final c in items ?? [])
                        Tile(
                          icon: Icons.article_outlined,
                          title: c['title'],
                          subtitle: 'Pages ${c['start_page']} to ${c['end_page']}',
                          onTap: () => edit(c),
                          trailing: IconButton(
                              icon: const Icon(Icons.delete_outline, color: AppColors.danger), onPressed: () => remove(c)),
                        ),
                    ])),
        ]),
      );
}
