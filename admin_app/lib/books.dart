import 'dart:convert';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'chapters.dart';
import 'main.dart';

class Books extends StatefulWidget {
  const Books({super.key});
  @override
  State<Books> createState() => _BooksState();
}

class _BooksState extends State<Books> {
  List? items;
  bool busy = false;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    try {
      final d = await api('owner/books/');
      if (mounted) setState(() => items = d['items']);
    } catch (e) {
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
    if (a == 'delete' && await ask(context, 'Delete ${b['title']}?', []) == null) return;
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
        floatingActionButton: FloatingActionButton(
            onPressed: busy ? null : upload,
            child: busy ? const CircularProgressIndicator() : const Icon(Icons.upload_file)),
        body: items == null
            ? const Center(child: CircularProgressIndicator())
            : ListView(padding: const EdgeInsets.fromLTRB(8, 8, 8, 90), children: [
                for (final b in items!)
                  Card(child: ListTile(
                    title: Text(b['title']),
                    onTap: () async {
                      await Navigator.push(context, MaterialPageRoute(builder: (_) => Chapters(b)));
                      load();
                    },
                    subtitle: Text('Class ${b['class_name']}  •  ${b['subject']}  •  ${b['pages']} pages, '
                        '${b['chapters']} chapters  •  ${b['published'] ? 'Published' : 'Draft'}'),
                    trailing: PopupMenuButton<String>(
                        onSelected: (a) => act(b, a),
                        itemBuilder: (_) => [
                              PopupMenuItem(value: b['published'] ? 'draft' : 'publish',
                                  child: Text(b['published'] ? 'Unpublish' : 'Publish')),
                              const PopupMenuItem(value: 'delete', child: Text('Delete')),
                            ]),
                  )),
              ]),
      );
}
