import 'dart:io';

import 'package:path_provider/path_provider.dart';

/// Phone mein save hui PDF (paper / answer key) ki ek jagah ki list.
class DownloadItem {
  DownloadItem({required this.file, required this.fileName, required this.bytes, required this.modified});
  final File file;
  final String fileName;
  final int bytes;
  final DateTime modified;

  bool get isKey => fileName.toLowerCase().endsWith('_key.pdf');

  /// 'p12_Mid_Term_key.pdf' -> 'Mid Term'
  String get title {
    var n = fileName;
    if (n.toLowerCase().endsWith('.pdf')) n = n.substring(0, n.length - 4);
    if (n.endsWith('_key')) n = n.substring(0, n.length - 4);
    n = n.replaceFirst(RegExp(r'^p\d+_'), '');
    n = n.replaceAll('_', ' ').trim();
    return n.isEmpty ? fileName : n;
  }
}

class Downloads {
  static Future<Directory> dir() async {
    final d = Directory('${(await getApplicationDocumentsDirectory()).path}/pdfs');
    if (!await d.exists()) await d.create(recursive: true);
    return d;
  }

  static Future<File> file(String name) async => File('${(await dir()).path}/$name');

  /// Nayi pehle.
  static Future<List<DownloadItem>> list() async {
    final out = <DownloadItem>[];
    try {
      final d = await dir();
      await for (final e in d.list()) {
        if (e is! File || !e.path.toLowerCase().endsWith('.pdf')) continue;
        try {
          final st = await e.stat();
          out.add(DownloadItem(
            file: e,
            fileName: e.uri.pathSegments.isEmpty ? e.path : e.uri.pathSegments.last,
            bytes: st.size,
            modified: st.modified,
          ));
        } catch (_) {}
      }
    } catch (_) {}
    out.sort((a, b) => b.modified.compareTo(a.modified));
    return out;
  }

  static Future<int> totalBytes() async {
    var n = 0;
    for (final i in await list()) {
      n += i.bytes;
    }
    return n;
  }

  static Future<void> delete(DownloadItem i) async {
    try {
      if (await i.file.exists()) await i.file.delete();
    } catch (_) {}
  }

  static Future<void> clearAll() async {
    for (final i in await list()) {
      await delete(i);
    }
  }
}
