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
  var lang = 'auto'; // paper ki zaban: auto (sawalon se), en, ur (RTL), bi (dono)
  return showModalBottomSheet<void>(
    context: context,
    showDragHandle: true,
    builder: (ctx) => SafeArea(
      child: StatefulBuilder(builder: (ctx, setSheet) => Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
            child: SegmentedButton<String>(
              showSelectedIcon: false,
              segments: const [
                ButtonSegment(value: 'auto', label: Text('Auto')),
                ButtonSegment(value: 'en', label: Text('English')),
                ButtonSegment(value: 'ur', label: Text('اردو')),
                ButtonSegment(value: 'bi', label: Text('Both')),
              ],
              selected: {lang},
              onSelectionChanged: (v) => setSheet(() => lang = v.first),
            ),
          ),
          ListTile(
            leading: const Icon(Icons.picture_as_pdf_rounded, color: AppColors.navy),
            title: const Text('Paper (PDF)'),
            subtitle: const Text('Print or share'),
            onTap: () {
              Navigator.pop(ctx);
              _run(context, paper, 'paper', lang: lang);
            },
          ),
          ListTile(
            leading: const Icon(Icons.key_rounded, color: AppColors.ok),
            title: const Text('Answer key'),
            subtitle: const Text('With correct answers'),
            onTap: () {
              Navigator.pop(ctx);
              _run(context, paper, 'key', lang: lang);
            },
          ),
          ListTile(
            leading: const Icon(Icons.table_rows_rounded, color: AppColors.orange),
            title: const Text('Award list'),
            subtitle: const Text('Marks entry sheet'),
            onTap: () {
              Navigator.pop(ctx);
              _award(context, paper);
            },
          ),
        ],
      )),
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
        decoration: const InputDecoration(labelText: 'How many rows? (1 to 100)'),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('No')),
        TextButton(
          onPressed: () {
            final n = int.tryParse(ctl.text.trim());
            Navigator.pop(ctx, n == null ? 40 : n.clamp(1, 100).toInt());
          },
          child: const Text('Open'),
        ),
      ],
    ),
  );
  ctl.dispose();
  if (rows == null || !context.mounted) return;
  await _openPage(context, paper, 'award', rows: rows);
}

Future<void> _openPage(BuildContext context, PaperInfo paper, String type, {int? rows, String lang = 'auto'}) async {
  final s = AppScope.of(context);
  final nav = Navigator.of(context);
  _busyDialog(context);
  String? url;
  try {
    final r = await s.api.get('papers/${paper.id}/print-link/', query: {'type': type, if (rows != null) 'rows': '$rows', if (lang != 'auto') 'lang': lang});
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
Future<void> _run(BuildContext context, PaperInfo paper, String type, {String lang = 'auto'}) async {
  // Urdu ya dono zabanon ka paper: PDF ki jagah server ka print page (Nastaleeq + RTL).
  if (lang == 'ur' || lang == 'bi') return _openPage(context, paper, type, lang: lang);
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
      if (context.mounted) await _openPage(context, paper, type, lang: lang);
      return;
    }
  } catch (e) {
    final saved = await _localFile(name);
    if (e is ApiException && e.isNetwork && await saved.exists()) {
      file = saved;
      offlineCopy = true;
    } else {
      nav.pop();
      _snack(context, e is ApiException ? e.message : 'The PDF could not be made. Please try again.');
      return;
    }
  }
  nav.pop();
  if (file == null || !context.mounted) return;
  if (offlineCopy) _snack(context, 'You are offline. Opening the previously saved PDF (it may be outdated if the paper changed).');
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
            child: Text('PDF saved on your phone. It opens without internet.', textAlign: TextAlign.center, style: TextStyle(color: AppColors.muted)),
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
                _snack(context, 'Printing could not start. Please try again.');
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
                _snack(context, 'Sharing failed. Please try again.');
              }
            },
          ),
        ],
      ),
    ),
  );
}
