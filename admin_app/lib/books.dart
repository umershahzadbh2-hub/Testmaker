import 'dart:convert';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'chapters.dart';
import 'main.dart';
import 'theme.dart';
import 'widgets.dart';

class Books extends StatefulWidget {
  const Books({super.key});
  @override
  State<Books> createState() => _BooksState();
}

class _BooksState extends State<Books> {
  List? items;
  bool busy = false;

  String? error;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    if (error != null) setState(() => error = null);
    try {
      final d = await api('owner/books/');
      if (mounted) setState(() => items = d['items']);
    } catch (e) {
      if (mounted && items == null) setState(() => error = '$e');
      say(e);
    }
  }

  Future<void> upload() async {
    final pick = await FilePicker.platform.pickFiles(type: FileType.custom, allowedExtensions: ['pdf']);
    final path = pick?.files.single.path;
    if (path == null || !mounted) return;
    final v = await ask(context, 'Book details', ['Title', 'Class', 'Subject', 'Board (optional)']);
    if (v == null || !mounted) return;
    setState(() => busy = true);
    try {
      final req = http.MultipartRequest('POST', Uri.parse('${prefs.getString('server')}/api/owner/books/new/'))
        ..headers['Authorization'] = 'Bearer ${prefs.getString('token')}'
        ..fields.addAll({'title': v[0], 'class_name': v[1], 'subject_name': v[2], 'board': v[3]})
        ..files.add(await http.MultipartFile.fromPath('file', path));
      final r = await http.Response.fromStream(await req.send().timeout(const Duration(minutes: 5)));
      if (r.statusCode == 413) throw 'The file is too big for the server.';
      if (r.statusCode >= 400) throw jsonDecode(utf8.decode(r.bodyBytes))['error'] ?? 'Upload failed.';
      say('Uploaded as draft.');
      await load();
    } catch (e) {
      say(e);
    }
    if (mounted) setState(() => busy = false);
  }

  Future<void> act(Map b, String a) async {
    if (a == 'delete' && !await confirm(context, 'Delete book?', message: b['title'], action: 'Delete', danger: true)) return;
    try {
      await api('owner/books/${b['id']}/', {'action': a});
      say('Done.');
      await load();
    } catch (e) {
      say(e);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Global books')),
        floatingActionButton: FloatingActionButton.extended(
            onPressed: busy ? null : upload,
            icon: busy
                ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                : const Icon(Icons.upload_file),
            label: Text(busy ? 'Uploading...' : 'Upload PDF')),
        body: items == null
            ? (error != null
                ? Message(error!, icon: Icons.cloud_off_outlined, onRetry: load)
                : const Center(child: CircularProgressIndicator()))
            : items!.isEmpty
                ? const Message('No books yet. Upload a PDF to start.', icon: Icons.menu_book_outlined)
                : ListView(padding: const EdgeInsets.fromLTRB(14, 14, 14, 90), children: [
                    for (final b in items!)
                      Tile(
                        icon: Icons.menu_book_outlined,
                        title: b['title'],
                        subtitle: 'Class ${b['class_name']}  •  ${b['subject']}',
                        badges: [
                          Badge2(b['published'] ? 'Published' : 'Draft', color: b['published'] ? AppColors.ok : AppColors.orange),
                          Badge2('${b['pages']} pages'),
                          Badge2('${b['chapters']} chapters'),
                        ],
                        onTap: () async {
                          await Navigator.push(context, MaterialPageRoute(builder: (_) => Chapters(b)));
                          load();
                        },
                        trailing: PopupMenuButton<String>(
                            onSelected: (a) => act(b, a),
                            itemBuilder: (_) => [
                                  PopupMenuItem(value: b['published'] ? 'draft' : 'publish',
                                      child: Text(b['published'] ? 'Unpublish' : 'Publish')),
                                  const PopupMenuItem(value: 'delete', child: Text('Delete')),
                                ]),
                      ),
                  ]),
      );
}
