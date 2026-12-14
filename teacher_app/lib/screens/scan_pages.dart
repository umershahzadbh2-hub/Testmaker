import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:google_mlkit_document_scanner/google_mlkit_document_scanner.dart';
import 'package:image_picker/image_picker.dart';

import '../format.dart';
import '../models.dart';
import '../services/api.dart';
import '../services/app_state.dart';
import '../services/scan_draft.dart';
import '../services/scan_store.dart';
import '../theme.dart';
import '../widgets.dart';

/// Ek scan book ke pages: scan, rotate, retake, tarteeb, upload queue, finish.
/// Pop value true = book tayyar ho gayi.
class ScanPagesScreen extends StatefulWidget {
  const ScanPagesScreen({super.key, required this.bookId, required this.title});
  final int bookId;
  final String title;

  @override
  State<ScanPagesScreen> createState() => _ScanPagesScreenState();
}

class _ScanPagesScreenState extends State<ScanPagesScreen> {
  static const int _batch = 30;

  late AppState _s;
  late ScanStore _store;
  late ScanDraft _d;
  bool _started = false;
  bool _loading = true;
  bool _busy = false; // scan ya edit chal raha hai
  bool _uploading = false;
  bool _synced = false; // server se mel ho chuka
  String? _error;
  String _dir = '';
  int _maxPages = 400;
  CancelToken? _cancel;
  final Map<int, Future<Uint8List>> _remote = {};

  String get _base => 'books/${widget.bookId}/pages/';

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      _store = ScanStore(_s.username);
      Future.microtask(_open);
    }
  }

  @override
  void dispose() {
    _cancel?.cancel();
    super.dispose();
  }

  Future<void> _open() async {
    try {
      _d = await _store.load(widget.bookId) ?? ScanDraft(bookId: widget.bookId, title: widget.title);
      _dir = (await _store.dir(widget.bookId)).path;
    } catch (e) {
      if (mounted) Navigator.of(context).pop();
      return;
    }
    try {
      await _sync();
    } catch (e) {
      _error = errText(e); // net nahi: scan jari rahe, upload se pehle mel hoga
    }
    if (mounted) setState(() => _loading = false);
  }

  /// Server ke pages se mel.
  Future<void> _sync({bool force = false}) async {
    final r = await _s.api.get(_base);
    _maxPages = asInt(r['max_pages']) > 0 ? asInt(r['max_pages']) : _maxPages;
    final sizes = [for (final p in (r['pages'] as List?) ?? const []) asInt((p as Map)['size'])];
    if (_d.reconcile(sizes, force: force)) _remote.clear();
    _synced = true;
    await _store.save(_d);
  }

  Future<List<String>> _scan(int limit) async {
    final scanner = DocumentScanner(
      options: DocumentScannerOptions(
        documentFormats: {DocumentFormat.jpeg},
        mode: ScannerMode.full,
        pageLimit: limit,
        isGalleryImport: true,
      ),
    );
    try {
      final result = await scanner.scanDocument();
      final Object? images = result.images;
      return images is List ? images.cast<String>() : <String>[];
    } finally {
      scanner.close();
    }
  }

  /// Scanner kholo. replace = us page ko dobara lo; camera = sada camera (scanner na chale to).
  Future<void> _capture({int? replace, bool camera = false}) async {
    final room = _maxPages - _d.pages.length;
    if (replace == null && room <= 0) {
      setState(() => _error = 'A book can have at most $_maxPages pages.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      List<String> paths;
      if (camera) {
        final x = await ImagePicker().pickImage(source: ImageSource.camera, maxWidth: 2400, maxHeight: 2400);
        paths = x == null ? [] : [x.path];
      } else {
        paths = await _scan(replace != null ? 1 : (room < _batch ? room : _batch));
      }
      if (replace != null) {
        if (paths.isNotEmpty) await _replace(replace, await _store.addImage(_d.bookId, paths.first));
      } else {
        for (final path in paths) {
          _d.pages.add(await _store.addImage(_d.bookId, path));
          await _store.save(_d); // har page foran mehfooz
          if (mounted) setState(() {});
        }
      }
    } catch (e) {
      // scanner band karna (back) galti nahi
      if (!'$e'.toLowerCase().contains('cancel') && mounted) {
        setState(() => _error = e is ApiException
            ? e.message
            : 'The scanner could not finish. Try again, or use "Simple camera" from the menu.');
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _replace(int i, ScanPage next) async {
    final old = _d.pages[i];
    if (old.uploaded) {
      try {
        final r = await _s.api.upload('$_base${i + 1}/',
            fields: const {},
            fileField: 'image',
            filePath: '$_dir/${next.file}',
            fileName: next.file!,
            contentType: _type(next.file!));
        next
          ..uploaded = true
          ..size = asInt((r['page'] as Map?)?['size']);
      } catch (_) {
        await _store.deleteFile(_d.bookId, next.file);
        rethrow;
      }
      _remote.remove(i);
    }
    _d.pages[i] = next;
    await _store.deleteFile(_d.bookId, old.file);
    await _store.save(_d);
  }

  String _type(String name) => name.endsWith('.jpg') ? 'image/jpeg' : 'image/webp';

  Future<void> _edit(Future<void> Function() action) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action();
    } catch (e) {
      _error = errText(e);
      try {
        await _sync(force: true); // pata nahi server par hua ya nahi
      } catch (_) {
        _synced = false;
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _rotate(int i) => _edit(() async {
        final p = _d.pages[i];
        final source = p.file != null
            ? '$_dir/${p.file}'
            : await _store.writeTemp(_d.bookId, await _s.api.getBytes('$_base${i + 1}/image/'));
        await _replace(i, await _store.addImage(_d.bookId, source, rotate: 90));
      });

  Future<void> _delete(int i) => _edit(() async {
        final p = _d.pages[i];
        if (p.uploaded) {
          await _s.api.delete('$_base${i + 1}/');
          _remote.clear(); // numbers badal gaye
        }
        _d.pages.removeAt(i);
        await _store.deleteFile(_d.bookId, p.file);
        await _store.save(_d);
      });

  Future<void> _move(int i, int step) async {
    final j = i + step;
    if (j < 0 || j >= _d.pages.length) return;
    if (_d.pages[i].uploaded != _d.pages[j].uploaded) {
      setState(() => _error = 'Upload the remaining pages first, then you can move this page.');
      return;
    }
    await _edit(() async {
      final uploaded = _d.pages[i].uploaded;
      final p = _d.pages.removeAt(i);
      _d.pages.insert(j, p);
      if (uploaded) {
        final order = [for (var n = 1; n <= _d.uploadedCount; n++) n];
        order[i] = j + 1;
        order[j] = i + 1;
        await _s.api.post('${_base}reorder/', body: {'order': order});
        _remote.clear();
      }
      await _store.save(_d);
    });
  }

  /// Baqi pages ek ek karke. Net tootay to 3 koshish; phir ruk kar "Upload" button.
  Future<void> _upload() async {
    final cancel = CancelToken();
    setState(() {
      _uploading = true;
      _error = null;
      _cancel = cancel;
    });
    var tries = 0;
    try {
      await _sync();
      while (!cancel.cancelled && _d.pendingCount > 0) {
        final i = _d.uploadedCount;
        final p = _d.pages[i];
        if (p.file == null || !await File('$_dir/${p.file}').exists()) {
          _d.pages.removeAt(i);
          await _store.save(_d);
          throw ApiException('A page image was missing on the phone and was removed. Scan it again.', status: 400);
        }
        p.sending = true;
        await _store.save(_d);
        try {
          final r = await _s.api.upload(_base,
              fields: {'number': '${i + 1}'},
              fileField: 'image',
              filePath: '$_dir/${p.file}',
              fileName: p.file!,
              contentType: _type(p.file!),
              cancel: cancel);
          p
            ..uploaded = true
            ..sending = false
            ..size = asInt((r['page'] as Map?)?['size']);
          await _store.save(_d);
          tries = 0;
          if (mounted) setState(() {});
        } on ApiException catch (e) {
          if (cancel.cancelled) break;
          final retry = e.isNetwork || e.status >= 500 || e.code == 'page_exists';
          if (!retry || ++tries > 3) rethrow;
          await Future<void>.delayed(Duration(seconds: const [1, 3, 8][tries - 1]));
          try {
            await _sync();
          } on ApiException catch (again) {
            if (!again.isNetwork) rethrow;
          }
        }
      }
    } catch (e) {
      if (!cancel.cancelled) _error = errText(e);
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  Future<void> _finish() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await _sync();
      if (_d.pendingCount > 0 || _d.pages.isEmpty) return;
      await _s.api.post('books/${widget.bookId}/finish/');
      await _store.remove(widget.bookId);
      _s.libraryChanged();
      if (mounted) Navigator.of(context).pop(true);
    } catch (e) {
      _error = errText(e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _thumb(int i, {bool full = false}) {
    final p = _d.pages[i];
    if (p.file != null) {
      return Image.file(File('$_dir/${p.file}'), fit: BoxFit.contain, cacheWidth: full ? null : 400);
    }
    return FutureBuilder<Uint8List>(
      future: _remote[i] ??= _s.api.getBytes('$_base${i + 1}/image/'),
      builder: (_, snap) => snap.hasData
          ? Image.memory(snap.data!, fit: BoxFit.contain, cacheWidth: full ? null : 400)
          : Center(child: Icon(snap.hasError ? Icons.cloud_off_rounded : Icons.hourglass_empty, color: AppColors.muted)),
    );
  }

  void _preview(int i) {
    showDialog<void>(
      context: context,
      builder: (ctx) => Dialog(
        child: InteractiveViewer(maxScale: 5, child: Padding(padding: const EdgeInsets.all(8), child: _thumb(i, full: true))),
      ),
    );
  }

  Widget _card(int i) {
    final p = _d.pages[i];
    final locked = _busy || _uploading;
    // upload ho chuke page par badlav server se mel ke baghair nahi
    final canEdit = !locked && (!p.uploaded || _synced);
    return AppCard(
      padding: const EdgeInsets.all(8),
      child: Row(
        children: [
          GestureDetector(
            onTap: () => _preview(i),
            child: SizedBox(width: 72, height: 96, child: _thumb(i)),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Page ${i + 1}', style: Theme.of(context).textTheme.titleSmall),
                Text('${fmtBytes(p.size)} · ${p.uploaded ? 'Uploaded' : 'Waiting'}',
                    style: const TextStyle(color: AppColors.muted, fontSize: 13)),
                Row(
                  children: [
                    IconButton(tooltip: 'Move up', onPressed: canEdit && i > 0 ? () => _move(i, -1) : null, icon: const Icon(Icons.arrow_upward)),
                    IconButton(
                        tooltip: 'Move down',
                        onPressed: canEdit && i < _d.pages.length - 1 ? () => _move(i, 1) : null,
                        icon: const Icon(Icons.arrow_downward)),
                    IconButton(tooltip: 'Rotate', onPressed: canEdit ? () => _rotate(i) : null, icon: const Icon(Icons.rotate_right)),
                    IconButton(tooltip: 'Retake', onPressed: canEdit ? () => _capture(replace: i) : null, icon: const Icon(Icons.camera_alt_outlined)),
                    IconButton(tooltip: 'Delete', onPressed: canEdit ? () => _delete(i) : null, icon: const Icon(Icons.delete_outline)),
                  ].map((b) => Expanded(child: b)).toList(),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final idle = !_loading && !_busy && !_uploading;
    return PopScope(
      // pages phone mein mehfooz hain, sirf chalte kaam ke beech bahar na jayein
      canPop: !_uploading && !_busy,
      child: Scaffold(
        appBar: AppBar(
          title: Text(widget.title, maxLines: 1, overflow: TextOverflow.ellipsis),
          actions: [
            PopupMenuButton<String>(
              enabled: idle,
              onSelected: (_) => _capture(camera: true),
              itemBuilder: (_) => const [PopupMenuItem(value: 'camera', child: Text('Simple camera'))],
            ),
          ],
        ),
        body: _loading
            ? const SkeletonList()
            : Column(
                children: [
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
                    child: Text('${_d.pages.length} pages · ${fmtBytes(_d.totalBytes)} · ${_d.pendingCount} to upload',
                        style: const TextStyle(color: AppColors.muted)),
                  ),
                  if (_uploading && _d.pages.isNotEmpty)
                    Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 16),
                      child: LinearProgressIndicator(value: _d.uploadedCount / _d.pages.length, color: AppColors.orange),
                    ),
                  if (_busy) const LinearProgressIndicator(color: AppColors.orange),
                  if (_error != null)
                    Padding(
                      padding: const EdgeInsets.fromLTRB(16, 6, 16, 0),
                      child: Text(_error!, style: const TextStyle(color: AppColors.danger)),
                    ),
                  Expanded(
                    child: _d.pages.isEmpty
                        ? const EmptyState(
                            icon: Icons.document_scanner_outlined,
                            title: 'No pages yet',
                            message: 'Tap "Scan pages". Scan about 10 pages at a time so they are saved often.',
                          )
                        : ListView.separated(
                            padding: const EdgeInsets.all(16),
                            itemCount: _d.pages.length,
                            separatorBuilder: (_, __) => const SizedBox(height: 8),
                            itemBuilder: (_, i) => _card(i),
                          ),
                  ),
                  SafeArea(
                    top: false,
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
                      child: Row(
                        children: [
                          Expanded(
                            child: OutlinedButton.icon(
                              onPressed: idle ? () => _capture() : null,
                              icon: const Icon(Icons.document_scanner_rounded),
                              label: const Text('Scan pages'),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: _uploading
                                ? FilledButton(onPressed: () => _cancel?.cancel(), child: const Text('Stop'))
                                : _d.pendingCount > 0
                                    ? FilledButton(onPressed: idle ? _upload : null, child: const Text('Upload'))
                                    : FilledButton(
                                        onPressed: idle && _d.pages.isNotEmpty ? _finish : null,
                                        child: const Text('Finish book'),
                                      ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
      ),
    );
  }
}
