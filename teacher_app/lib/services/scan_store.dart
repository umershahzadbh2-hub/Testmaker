import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_image_compress/flutter_image_compress.dart';
import 'package:path_provider/path_provider.dart';

import 'scan_draft.dart';

/// Scan drafts phone mein: <documents>/scans/<user>/<bookId>/ (images + draft.json).
class ScanStore {
  ScanStore(this.username);
  final String username;

  /// Chhoti side itni (A4 par taqreeban 150 dpi); server lambi side 2000 px tak rakhta hai.
  static const int _side = 1240;
  static const int _quality = 65;
  static int _seq = 0;

  Future<Directory> _root() async {
    final docs = await getApplicationDocumentsDirectory();
    final user = username.replaceAll(RegExp(r'[^A-Za-z0-9_-]'), '_');
    return Directory('${docs.path}/scans/$user');
  }

  Future<Directory> dir(int bookId) async => Directory('${(await _root()).path}/$bookId').create(recursive: true);

  Future<ScanDraft?> load(int bookId) async {
    try {
      final f = File('${(await _root()).path}/$bookId/draft.json');
      if (!await f.exists()) return null;
      return ScanDraft.fromJson(Map<String, dynamic>.from(jsonDecode(await f.readAsString()) as Map));
    } catch (_) {
      return null; // kharab record: server se dobara ban jayega
    }
  }

  Future<List<ScanDraft>> all() async {
    final root = await _root();
    if (!await root.exists()) return [];
    final out = <ScanDraft>[];
    await for (final e in root.list()) {
      final id = int.tryParse(e.uri.pathSegments.lastWhere((s) => s.isNotEmpty));
      final d = id == null ? null : await load(id);
      if (d != null) out.add(d);
    }
    return out;
  }

  /// Pehle tmp file, phir rename: app beech mein band ho to record adhoora na rahe.
  Future<void> save(ScanDraft d) async {
    final folder = await dir(d.bookId);
    final tmp = File('${folder.path}/draft.tmp');
    await tmp.writeAsString(jsonEncode(d.toJson()), flush: true);
    await tmp.rename('${folder.path}/draft.json');
  }

  Future<void> remove(int bookId) async {
    final folder = Directory('${(await _root()).path}/$bookId');
    if (await folder.exists()) await folder.delete(recursive: true);
  }

  Future<void> deleteFile(int bookId, String? name) async {
    if (name == null) return;
    final f = File('${(await dir(bookId)).path}/$name');
    if (await f.exists()) await f.delete();
  }

  /// Image ko chhota WebP banakar draft folder mein rakho (rotate: 0 ya 90).
  Future<ScanPage> addImage(int bookId, String source, {int rotate = 0}) async {
    Uint8List? data;
    var ext = 'webp';
    try {
      data = await FlutterImageCompress.compressWithFile(source,
          minWidth: _side, minHeight: _side, quality: _quality, rotate: rotate, format: CompressFormat.webp);
    } on UnsupportedError {
      data = null;
    }
    if (data == null) {
      // WebP na ban sake to JPEG; server WebP bana dega
      ext = 'jpg';
      data = await FlutterImageCompress.compressWithFile(source,
          minWidth: _side, minHeight: _side, quality: _quality, rotate: rotate);
    }
    if (data == null) throw const FileSystemException('image could not be processed');
    final name = 'p${DateTime.now().microsecondsSinceEpoch}_${_seq++}.$ext';
    await File('${(await dir(bookId)).path}/$name').writeAsBytes(data, flush: true);
    return ScanPage(file: name, size: data.length);
  }

  /// Sirf server wali image (rotate ke liye) phone par utaro.
  Future<String> writeTemp(int bookId, Uint8List bytes) async {
    final path = '${(await dir(bookId)).path}/tmp_download.webp';
    await File(path).writeAsBytes(bytes, flush: true);
    return path;
  }
}
