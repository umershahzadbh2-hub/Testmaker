import 'package:flutter/material.dart';

import '../format.dart';
import '../l10n.dart';
import '../services/downloads.dart';
import '../theme.dart';
import '../widgets.dart';
import 'paper_output.dart';

/// Mere downloads: phone mein save hui paper / answer key PDF. Net ke baghair khulti, print aur share hoti hain.
class DownloadsScreen extends StatefulWidget {
  const DownloadsScreen({super.key});

  @override
  State<DownloadsScreen> createState() => _DownloadsScreenState();
}

class _DownloadsScreenState extends State<DownloadsScreen> {
  List<DownloadItem>? _items;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final l = await Downloads.list();
    if (mounted) setState(() => _items = l);
  }

  Future<bool> _confirm(String title, String body, String yes) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: Text(body),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(tr('No', 'No'))),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(yes)),
        ],
      ),
    );
    return ok == true;
  }

  Future<void> _delete(DownloadItem i) async {
    if (!await _confirm(tr('PDF hatayen?', 'Delete this PDF?'), i.title, tr('Haan, hatayen', 'Yes, delete'))) return;
    await Downloads.delete(i);
    await _load();
  }

  Future<void> _deleteAll() async {
    if (!await _confirm(tr('Sab PDF hatayen?', 'Delete all PDFs?'),
        tr('All saved PDFs will be removed from this phone. Your papers stay on the server.',
            'All saved PDFs will be removed from this phone. Papers stay on the server.'),
        tr('Haan, sab hatayen', 'Yes, delete all'))) return;
    await Downloads.clearAll();
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    final items = _items;
    return Scaffold(
      appBar: AppBar(
        title: Text(tr('Mere downloads', 'My downloads')),
        actions: [
          if (items != null && items.isNotEmpty)
            IconButton(tooltip: tr('Sab hatayen', 'Delete all'), onPressed: _deleteAll, icon: const Icon(Icons.delete_sweep_outlined)),
        ],
      ),
      body: items == null
          ? const SkeletonList(count: 4)
          : items.isEmpty
              ? EmptyState(
                  icon: Icons.download_done_rounded,
                  title: tr('Abhi koi PDF save nahi', 'No saved PDFs yet'),
                  message: tr('Create a PDF of a paper or answer key and it will be saved here on your phone.',
                      'When you make a paper or answer key PDF, it is saved here on your phone.'),
                )
              : RefreshIndicator(
                  onRefresh: _load,
                  child: ListView.separated(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: const EdgeInsets.all(16),
                    itemCount: items.length,
                    separatorBuilder: (_, __) => const SizedBox(height: 10),
                    itemBuilder: (_, n) {
                      final i = items[n];
                      return AppCard(
                        onTap: () => showPdfActions(context, i.file, i.title),
                        child: Row(
                          children: [
                            Icon(i.isKey ? Icons.key_rounded : Icons.picture_as_pdf_rounded,
                                color: i.isKey ? AppColors.ok : AppColors.navy),
                            const SizedBox(width: 12),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(i.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.titleSmall),
                                  Text(
                                    '${i.isKey ? tr('Answer key', 'Answer key') : tr('Paper', 'Paper')}  -  ${fmtBytes(i.bytes)}  -  ${fmtDate(i.modified.toIso8601String())}',
                                    style: const TextStyle(color: AppColors.muted, fontSize: 12),
                                  ),
                                ],
                              ),
                            ),
                            IconButton(
                              tooltip: tr('Hatayen', 'Delete'),
                              onPressed: () => _delete(i),
                              icon: const Icon(Icons.delete_outline_rounded, color: AppColors.danger),
                            ),
                          ],
                        ),
                      );
                    },
                  ),
                ),
    );
  }
}
