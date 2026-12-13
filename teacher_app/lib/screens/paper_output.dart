import 'dart:io';

import 'package:flutter/material.dart';
import 'package:printing/printing.dart';
import 'package:share_plus/share_plus.dart';

import '../format.dart';
import '../models.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../services/downloads.dart';
import '../theme.dart';
import 'print_page.dart';

/// Paper ke Print / PDF / Answer key / Award list ki sheet (Paper edit screen se).
Future<void> showPaperOutputs(BuildContext context, PaperInfo paper) {
  return showModalBottomSheet<void>(
    context: context,
    showDragHandle: true,
    builder: (ctx) => SafeArea(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          ListTile(
            leading: const Icon(Icons.picture_as_pdf_rounded, color: AppColors.navy),
            title: const Text('Paper (PDF)'),
            subtitle: const Text('Print ya share'),
            onTap: () {
              Navigator.pop(ctx);
              _run(context, paper, 'paper');
            },
          ),
          ListTile(
            leading: const Icon(Icons.key_rounded, color: AppColors.ok),
            title: const Text('Answer key'),
            subtitle: const Text('Sahi jawab ke sath'),
            onTap: () {
              Navigator.pop(ctx);
              _run(context, paper, 'key');
            },
          ),
          ListTile(
            leading: const Icon(Icons.table_rows_rounded, color: AppColors.orange),
            title: const Text('Award list'),
            subtitle: const Text('Number likhne ki sheet'),
            onTap: () {
              Navigator.pop(ctx);
              _award(context, paper);
            },
          ),
        ],
      ),
    ),
  );
}

void _snack(BuildContext c, String m) {
  if (c.mounted) {
    ScaffoldMessenger.of(c).hideCurrentSnackBar();
    ScaffoldMessenger.of(c).showSnackBar(SnackBar(content: Text(m)));
  }
}

String _fileName(PaperInfo p, bool key) {
  final base = p.title.replaceAll(RegExp(r'[^A-Za-z0-9_-]+'), '_').replaceAll(RegExp(r'^_+|_+$'), '');
  return 'p${p.id}_${base.isEmpty ? 'paper_${p.id}' : base}${key ? '_key' : ''}.pdf';
}

Future<File> _localFile(String name) => Downloads.file(name);

Future<void> _award(BuildContext context, PaperInfo paper) async {
  final ctl = TextEditingController(text: '40');
  final rows = await showDialog<int>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text('Award list'),
      content: TextField(
        controller: ctl,
        keyboardType: TextInputType.number,
        decoration: const InputDecoration(labelText: 'Kitni rows? (1 se 100)'),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Nahi')),
        TextButton(
          onPressed: () {
            final n = int.tryParse(ctl.text.trim());
            Navigator.pop(ctx, n == null ? 40 : n.clamp(1, 100).toInt());
          },
          child: const Text('Kholein'),
        ),
      ],
    ),
  );
  ctl.dispose();
  if (rows == null || !context.mounted) return;
  await _openPage(context, paper, 'award', rows: rows);
}

Future<void> _openPage(BuildContext context, PaperInfo paper, String type, {int? rows}) async {
  final s = AppScope.of(context);
  final nav = Navigator.of(context);
  _busyDialog(context);
  String? url;
  try {
    final r = await s.api.get('papers/${paper.id}/print-link/', query: {'type': type, if (rows != null) 'rows': '$rows'});
    url = r['url'] as String?;
  } catch (e) {
    nav.pop();
    _snack(context, errText(e));
    return;
  }
  nav.pop();
  if (url == null || !context.mounted) return;
  final title = type == 'award' ? 'Award list - ${paper.title}' : (type == 'key' ? 'Key - ${paper.title}' : paper.title);
  await nav.push<void>(MaterialPageRoute(builder: (_) => PrintPageScreen(url: url!, title: title)));
}

void _busyDialog(BuildContext context) {
  showDialog<void>(
    context: context,
    barrierDismissible: false,
    builder: (_) => const PopScope(
      canPop: false,
      child: Center(child: Card(child: Padding(padding: EdgeInsets.all(24), child: CircularProgressIndicator()))),
    ),
  );
}

/// Paper ya key: server se PDF, phone mein save, phir Print / Share. Urdu paper ya net band ho to uska rasta.
Future<void> _run(BuildContext context, PaperInfo paper, String type) async {
  final s = AppScope.of(context);
  final nav = Navigator.of(context);
  final key = type == 'key';
  final name = _fileName(paper, key);
  _busyDialog(context);
  File? file;
  var offlineCopy = false;
  try {
    final r = await s.api.getFile('papers/${paper.id}/pdf/', query: {if (key) 'key': '1'}).timeout(const Duration(minutes: 2));
    if (r.bytes != null) {
      file = await _localFile(name);
      await file.writeAsBytes(r.bytes!, flush: true);
    } else if (r.json?['needs_print_page'] == true) {
      nav.pop();
      if (context.mounted) await _openPage(context, paper, type);
      return;
    }
  } catch (e) {
    final saved = await _localFile(name);
    if (e is ApiException && e.isNetwork && await saved.exists()) {
      file = saved;
      offlineCopy = true;
    } else {
      nav.pop();
      _snack(context, e is ApiException ? e.message : 'PDF nahi ban saka. Dobara koshish karein.');
      return;
    }
  }
  nav.pop();
  if (file == null || !context.mounted) return;
  if (offlineCopy) _snack(context, 'Net nahi hai. Pichli save ki hui PDF khol rahe hain (paper badla ho to purani ho sakti hai).');
  await showPdfActions(context, file, paper.title);
}

/// Save hui PDF par Print / Share (Mere downloads se bhi yahi khulta hai).
Future<void> showPdfActions(BuildContext context, File file, String title) {
  return showModalBottomSheet<void>(
    context: context,
    showDragHandle: true,
    builder: (ctx) => SafeArea(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Padding(
            padding: EdgeInsets.fromLTRB(16, 0, 16, 8),
            child: Text('PDF phone mein save ho gayi. Net ke baghair bhi khul jayegi.', textAlign: TextAlign.center, style: TextStyle(color: AppColors.muted)),
          ),
          ListTile(
            leading: const Icon(Icons.print_rounded, color: AppColors.navy),
            title: const Text('Print'),
            onTap: () async {
              Navigator.pop(ctx);
              try {
                final bytes = await file.readAsBytes();
                await Printing.layoutPdf(name: title, onLayout: (_) async => bytes);
              } catch (_) {
                _snack(context, 'Print shuru nahi ho saka. Dobara koshish karein.');
              }
            },
          ),
          ListTile(
            leading: const Icon(Icons.ios_share_rounded, color: AppColors.orange),
            title: const Text('Share (WhatsApp, email...)'),
            onTap: () async {
              Navigator.pop(ctx);
              try {
                await Share.shareXFiles([XFile(file.path, mimeType: 'application/pdf')], subject: title);
              } catch (_) {
                _snack(context, 'Share nahi ho saka. Dobara koshish karein.');
              }
            },
          ),
        ],
      ),
    ),
  );
}
