import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../l10n.dart';
import 'server_config.dart';

class ApiException implements Exception {
  ApiException(String message, {this.status = 0, this.code}) : _raw = message;
  final String _raw;

  /// Zaban ke mutabiq (English chuni ho to jaane pehchane messages English mein).
  String get message => tr(_raw);

  /// 0 = net/server tak pahunch hi nahi paye.
  final int status;
  final String? code;

  bool get isNetwork => status == 0;
  bool get isAuth => status == 401;
  bool get isCancelled => code == 'cancelled';

  @override
  String toString() => message;
}

/// getFile ka nateeja: ya to file ke bytes (PDF) ya JSON jawab (jaise needs_print_page).
class ApiFile {
  ApiFile.bytes(this.bytes) : json = null;
  ApiFile.json(this.json) : bytes = null;
  final Uint8List? bytes;
  final Map<String, dynamic>? json;
}

/// Upload rokne ke liye.
class CancelToken {
  bool cancelled = false;
  HttpClient? _client;

  void cancel() {
    cancelled = true;
    _client?.close(force: true);
  }
}

/// Teacher API ka client: Bearer token, timeout, saaf Roman Urdu errors.
class Api {
  Api({this.onUnauthorized});

  String? token;

  /// Token ke sath bheji gayi request par 401 aaye (token expire/password badla) to chalta hai.
  void Function()? onUnauthorized;

  final http.Client _client = http.Client();
  static const Duration _timeout = Duration(seconds: 25);
  static const Duration _stall = Duration(seconds: 60);

  Uri _uri(String path, Map<String, String>? query) {
    final base = ServerConfig.base;
    final uri = Uri.parse('$base/api/teacher/$path');
    return query == null ? uri : uri.replace(queryParameters: query);
  }

  /// Server ke raaste (jaise /api/teacher/logo/?v=..) ka poora address, sirf tasveer download ke liye.
  String absolute(String path) {
    final base = ServerConfig.base;
    return '$base$path';
  }

  Future<Map<String, dynamic>> get(String path, {Map<String, String>? query}) => _send('GET', path, query: query);

  Future<Map<String, dynamic>> post(String path, {Map<String, dynamic>? body, Duration? timeout}) =>
      _send('POST', path, body: body, timeout: timeout);

  Future<Map<String, dynamic>> put(String path, {Map<String, dynamic>? body}) => _send('PUT', path, body: body);

  Future<Map<String, dynamic>> delete(String path) => _send('DELETE', path);

  /// Server ne JSON na bheja ho (proxy / tunnel ka page): status se saaf paigham.
  static String _statusMessage(int status) {
    if (status == 413) return 'The file is too big for the server. Choose a smaller file.';
    if (status == 429) return 'Too many tries. Wait a few minutes and try again.';
    if (status >= 500) return 'The server is not responding properly. Try again in a few minutes.';
    return 'The server reply could not be read. Update the app, or ask your school admin ($status).';
  }

  Map<String, dynamic> _finish(int status, String body, bool hadToken) {
    Map<String, dynamic> data = {};
    try {
      final decoded = jsonDecode(body);
      if (decoded is Map<String, dynamic>) data = decoded;
    } catch (_) {}
    if (status >= 200 && status < 300 && data['ok'] == true) return data;
    final msg = (data['error'] as String?) ?? _statusMessage(status);
    if (status == 401 && hadToken) onUnauthorized?.call();
    throw ApiException(msg, status: status, code: data['code'] as String?);
  }

  Future<Map<String, dynamic>> _send(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body, Duration? timeout}) async {
    if (!ServerConfig.isConfigured) {
      throw ApiException('The app setting is incomplete. Contact the developer.');
    }
    final to = timeout ?? _timeout;
    final req = http.Request(method, _uri(path, query));
    req.headers['Accept'] = 'application/json';
    final t = token;
    if (t != null) req.headers['Authorization'] = 'Bearer $t';
    if (body != null) {
      req.headers['Content-Type'] = 'application/json';
      req.body = jsonEncode(body);
    }
    try {
      final streamed = await _client.send(req).timeout(to);
      final res = await http.Response.fromStream(streamed).timeout(to);
      return _finish(res.statusCode, utf8.decode(res.bodyBytes, allowMalformed: true), t != null);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw ApiException('Server ne der laga di. Net check karein aur dobara koshish karein.');
    } on IOException {
      throw ApiException('Internet nahi chal raha. Net check karein aur dobara koshish karein.');
    } on http.ClientException {
      throw ApiException('Internet nahi chal raha. Net check karein aur dobara koshish karein.');
    }
  }

  /// GET jis ka jawab PDF bhi ho sakta hai (bytes) ya JSON (ok/error). Bari file ke liye lamba timeout.
  Future<ApiFile> getFile(String path, {Map<String, String>? query}) async {
    if (!ServerConfig.isConfigured) {
      throw ApiException('The app setting is incomplete. Contact the developer.');
    }
    const to = Duration(seconds: 90);
    final req = http.Request('GET', _uri(path, query));
    final t = token;
    if (t != null) req.headers['Authorization'] = 'Bearer $t';
    try {
      final streamed = await _client.send(req).timeout(to);
      final res = await http.Response.fromStream(streamed).timeout(to);
      final ct = res.headers['content-type'] ?? '';
      if (res.statusCode == 200 && ct.contains('application/pdf')) return ApiFile.bytes(res.bodyBytes);
      return ApiFile.json(_finish(res.statusCode, utf8.decode(res.bodyBytes, allowMalformed: true), t != null));
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw ApiException('Server ne der laga di. Net check karein aur dobara koshish karein.');
    } on IOException {
      throw ApiException('Internet nahi chal raha. Net check karein aur dobara koshish karein.');
    } on http.ClientException {
      throw ApiException('Internet nahi chal raha. Net check karein aur dobara koshish karein.');
    }
  }

  /// Token wali image (scan page) ke bytes.
  Future<Uint8List> getBytes(String path) async {
    if (!ServerConfig.isConfigured) {
      throw ApiException('The app setting is incomplete. Contact the developer.');
    }
    final t = token;
    try {
      final res = await _client
          .get(_uri(path, null), headers: {if (t != null) 'Authorization': 'Bearer $t'}).timeout(_stall);
      if (res.statusCode == 200) return res.bodyBytes;
      _finish(res.statusCode, utf8.decode(res.bodyBytes, allowMalformed: true), t != null);
      throw ApiException('The page image could not be loaded.', status: res.statusCode);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      throw ApiException('Server ne der laga di. Net check karein aur dobara koshish karein.');
    } on IOException {
      throw ApiException('Internet nahi chal raha. Net check karein aur dobara koshish karein.');
    } on http.ClientException {
      throw ApiException('Internet nahi chal raha. Net check karein aur dobara koshish karein.');
    }
  }

  /// Bari file ka multipart upload, sahi progress ke sath (har tukde ke baad flush).
  Future<Map<String, dynamic>> upload(
    String path, {
    required Map<String, String> fields,
    required String fileField,
    required String filePath,
    required String fileName,
    void Function(int sent, int total)? onProgress,
    CancelToken? cancel,
    String contentType = 'application/pdf',
  }) async {
    if (!ServerConfig.isConfigured) {
      throw ApiException('The app setting is incomplete. Contact the developer.');
    }
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 20);
    cancel?._client = client;
    final t = token;
    try {
      final file = File(filePath);
      final total = await file.length();
      final boundary = '----tmteacher${DateTime.now().microsecondsSinceEpoch}';
      final safeName = fileName.replaceAll(RegExp(r'[\r\n"\\]'), '_');
      final head = StringBuffer();
      fields.forEach((k, v) {
        head.write('--$boundary\r\nContent-Disposition: form-data; name="$k"\r\n\r\n$v\r\n');
      });
      head.write('--$boundary\r\nContent-Disposition: form-data; name="$fileField"; filename="$safeName"\r\n'
          'Content-Type: $contentType\r\n\r\n');
      final headBytes = utf8.encode(head.toString());
      final tailBytes = utf8.encode('\r\n--$boundary--\r\n');

      final req = await client.postUrl(_uri(path, null)).timeout(_stall);
      req.headers.set(HttpHeaders.acceptHeader, 'application/json');
      if (t != null) req.headers.set(HttpHeaders.authorizationHeader, 'Bearer $t');
      req.headers.set(HttpHeaders.contentTypeHeader, 'multipart/form-data; boundary=$boundary');
      req.contentLength = headBytes.length + total + tailBytes.length;
      req.add(headBytes);
      var sent = 0;
      onProgress?.call(0, total);
      await for (final chunk in file.openRead()) {
        req.add(chunk);
        sent += chunk.length;
        await req.flush().timeout(_stall);
        onProgress?.call(sent, total);
      }
      req.add(tailBytes);
      final res = await req.close().timeout(const Duration(minutes: 3));
      final text = await res.transform(utf8.decoder).join().timeout(const Duration(minutes: 1));
      return _finish(res.statusCode, text, t != null);
    } on ApiException {
      rethrow;
    } on TimeoutException {
      if (cancel?.cancelled == true) throw ApiException('Upload stopped.', code: 'cancelled');
      throw ApiException('The upload took too long. Check your internet and try again.');
    } on FileSystemException {
      throw ApiException('Could not read the file from the phone. Choose the file again.');
    } on IOException {
      if (cancel?.cancelled == true) throw ApiException('Upload stopped.', code: 'cancelled');
      throw ApiException('The connection dropped and the upload did not finish. Check your internet and try again.');
    } finally {
      client.close(force: true);
    }
  }
}
