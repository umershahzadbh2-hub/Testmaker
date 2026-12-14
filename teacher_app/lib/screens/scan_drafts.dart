import 'package:flutter/material.dart';

import '../format.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../services/scan_store.dart';
import '../theme.dart';
import '../widgets.dart';
import 'scan_pages.dart';

/// Meri adhoori scan books (server ki list + phone mein baqi pages).
class ScanDraftsScreen extends StatefulWidget {
  const ScanDraftsScreen({super.key});

  @override
  State<ScanDraftsScreen> createState() => _ScanDraftsScreenState();
}

class _Item {
  _Item(this.id, this.title, this.pages, this.pending);
  final int id;
  final String title;
  final int pages;
  final int pending;
}

class _ScanDraftsScreenState extends State<ScanDraftsScreen> {
  late AppState _s;
  late ScanStore _store;
  bool _started = false;
  List<_Item>? _items;
  bool _offline = false;
  String? _error;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      _store = ScanStore(_s.username);
      Future.microtask(_load);
    }
  }

  Future<void> _load() async {
    setState(() => _error = null);
    try {
      final local = {for (final d in await _store.all()) d.bookId: d};
      var offline = false;
      var items = <_Item>[];
      try {
        final r = await _s.api.get('books/scan/');
        items = [
          for (final e in (r['drafts'] as List?) ?? const [])
            _Item(asInt((e as Map)['id']), (e['title'] as String?) ?? '', asInt(e['page_count']),
                local[asInt(e['id'])]?.pendingCount ?? 0)
        ];
        // jo draft server par nahi rahi (finish ya delete ho gayi) us ka phone record hatao
        final ids = {for (final i in items) i.id};
        for (final id in local.keys.where((id) => !ids.contains(id))) {
          await _store.remove(id);
        }
      } on ApiException catch (e) {
        if (!e.isNetwork) rethrow;
        offline = true;
        items = [for (final d in local.values) _Item(d.bookId, d.title, d.uploadedCount, d.pendingCount)];
      }
      if (mounted) {
        setState(() {
          _items = items;
          _offline = offline;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _error = errText(e));
    }
  }

  Future<void> _open(_Item item) async {
    final done = await Navigator.of(context)
        .push<bool>(MaterialPageRoute(builder: (_) => ScanPagesScreen(bookId: item.id, title: item.title)));
    if (!mounted) return;
    if (done == true) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Book is ready.')));
    await _load();
  }

  Future<void> _delete(_Item item) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete this draft?'),
        content: Text('"${item.title}" and its scanned pages will be removed.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('No')),
          TextButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('Yes, delete', style: TextStyle(color: AppColors.danger))),
        ],
      ),
    );
    if (ok != true) return;
    try {
      await _s.api.delete('books/${item.id}/');
      await _store.remove(item.id);
      await _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(errText(e))));
    }
  }

  @override
  Widget build(BuildContext context) {
    final items = _items;
    return Scaffold(
      appBar: AppBar(title: const Text('Unfinished scans')),
      body: _error != null
          ? ErrorState(message: _error!, onRetry: _load)
          : items == null
              ? const SkeletonList()
              : items.isEmpty
                  ? const EmptyState(icon: Icons.document_scanner_outlined, title: 'No unfinished scans')
                  : ListView(
                      padding: const EdgeInsets.all(16),
                      children: [
                        if (_offline) ...[const OfflineBanner(), const SizedBox(height: 10)],
                        for (final item in items)
                          Padding(
                            padding: const EdgeInsets.only(bottom: 10),
                            child: AppCard(
                              onTap: () => _open(item),
                              child: Row(
                                children: [
                                  Expanded(
                                    child: Column(
                                      crossAxisAlignment: CrossAxisAlignment.start,
                                      children: [
                                        Text(item.title, style: Theme.of(context).textTheme.titleSmall),
                                        Text('${item.pages} uploaded · ${item.pending} waiting on this phone',
                                            style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                                      ],
                                    ),
                                  ),
                                  IconButton(
                                      tooltip: 'Delete draft',
                                      onPressed: _offline ? null : () => _delete(item),
                                      icon: const Icon(Icons.delete_outline)),
                                ],
                              ),
                            ),
                          ),
                      ],
                    ),
    );
  }
}
