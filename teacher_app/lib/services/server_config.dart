import 'package:shared_preferences/shared_preferences.dart';

/// Server ka default address build ke waqt aata hai (--dart-define=API_BASE=...).
const String kApiBase = String.fromEnvironment('API_BASE', defaultValue: '');

/// Server ka address. Build wala default hai, lekin login screen se (school icon ko lamba dabayein)
/// badla ja sakta hai, taake GitHub Actions ka link badalne par APK dobara build na karni pare.
class ServerConfig {
  static const String _key = 'server_url_override';
  static String _override = '';

  /// Aakhir mein '/' ke baghair address (ya khali agar kuch set nahi).
  static String get base {
    final b = _override.isNotEmpty ? _override : kApiBase;
    return b.endsWith('/') ? b.substring(0, b.length - 1) : b;
  }

  static bool get isConfigured => base.isNotEmpty;
  static bool get hasOverride => _override.isNotEmpty;

  /// App shuru hote hi (main mein) ek dafa chalayen.
  static Future<void> load() async {
    try {
      final p = await SharedPreferences.getInstance();
      _override = normalize(p.getString(_key) ?? '') ?? '';
    } catch (_) {
      _override = '';
    }
  }

  /// Sahi ho to save karke true; ghalat ho to false.
  static Future<bool> save(String raw) async {
    final n = normalize(raw);
    if (n == null || n.isEmpty) return false;
    final p = await SharedPreferences.getInstance();
    await p.setString(_key, n);
    _override = n;
    return true;
  }

  /// Build wale default par wapas.
  static Future<void> reset() async {
    final p = await SharedPreferences.getInstance();
    await p.remove(_key);
    _override = '';
  }

  /// "test.example.com", "https://test.example.com/" wagera ko "https://test.example.com" banata hai.
  /// Ghalat (khali, http://, ghalat host) ho to null. Path/query hata di jati hai.
  static String? normalize(String raw) {
    var s = raw.trim();
    if (s.isEmpty || s.contains(RegExp(r'\s'))) return null;
    if (s.toLowerCase().startsWith('http://')) return null; // sirf HTTPS
    if (!s.toLowerCase().startsWith('https://')) s = 'https://$s';
    final uri = Uri.tryParse(s);
    if (uri == null || uri.host.isEmpty) return null;
    if (!uri.host.contains('.') && uri.host != 'localhost') return null;
    return 'https://${uri.host}${uri.hasPort ? ':${uri.port}' : ''}';
  }
}
