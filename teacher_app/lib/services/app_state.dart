import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../l10n.dart';
import 'api.dart';
import 'app_info.dart';
import 'downloads.dart';
import 'push.dart';

/// getCached ka nateeja: data aur yeh ke kya net band hone par purana (cache) data diya gaya.
class Loaded {
  Loaded(this.data, this.offline);
  final Map<String, dynamic> data;
  final bool offline;
}

/// Login ki halat: token, "me" (naam, role, school). Role-aware UI isi se chalti hai.
class AppState extends ChangeNotifier {
  AppState() {
    api = Api(onUnauthorized: _expired);
  }

  late final Api api;
  SharedPreferences? _prefs;

  bool ready = false;

  /// Zaban: 'ur' (Roman Urdu) ya 'en'. Logout par bhi yaad rehti hai.
  String lang = 'ur';

  /// Server ki app-info (kam az kam version, madad). Net na ho to pichli dafa ki.
  AppInfo info = const AppInfo();
  String? token;
  Map<String, dynamic>? me;

  /// Login screen par dikhane ke liye (jaise "session khatam ho gaya").
  String? notice;

  bool get loggedIn => token != null && me != null;
  bool get isAdmin => me?['is_admin'] == true;
  String get name => (me?['name'] as String?) ?? '';
  String get username => (me?['username'] as String?) ?? '';
  String get roleLabel => isAdmin ? 'School admin' : 'Teacher';
  Map<String, dynamic> get school => (me?['school'] as Map<String, dynamic>?) ?? const {};
  String get schoolName => (school['name'] as String?) ?? '';
  String get logoUrl => (school['logo_url'] as String?) ?? '';
  bool get mustChangePassword => me?['must_change_password'] == true;

  /// Library (subjects/books) badalne par bolo, taake Home aur Books tab dobara load karein.
  final ValueNotifier<int> libraryTick = ValueNotifier<int>(0);
  void libraryChanged() => libraryTick.value++;

  /// GET karo aur jawab phone mein rakh lo; net na ho to pichla jawab do (offline=true).
  Future<Loaded> getCached(String key, String path, {Map<String, String>? query}) async {
    final prefs = _prefs ?? await SharedPreferences.getInstance();
    final ck = 'c:$username:$key';
    try {
      final r = await api.get(path, query: query);
      await prefs.setString(ck, jsonEncode(r));
      return Loaded(r, false);
    } on ApiException catch (e) {
      if (e.isNetwork) {
        final saved = prefs.getString(ck);
        if (saved != null) {
          try {
            return Loaded(Map<String, dynamic>.from(jsonDecode(saved) as Map), true);
          } catch (_) {}
        }
      }
      rethrow;
    }
  }

  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    _prefs = prefs;
    lang = prefs.getString('lang') == 'en' ? 'en' : 'ur';
    Lang.code = lang;
    _loadSavedInfo(prefs);
    unawaited(refreshInfo());
    final saved = prefs.getString('token');
    if (saved != null) {
      token = saved;
      api.token = saved;
      try {
        final r = await api.get('me/');
        me = Map<String, dynamic>.from(r['me'] as Map);
        await prefs.setString('me', jsonEncode(me));
        unawaited(PushService.instance.onLogin(api)); // token refresh
      } on ApiException catch (e) {
        if (e.isNetwork) {
          // net nahi: pichli dafa ki maloomat se andar jane do
          final cached = prefs.getString('me');
          if (cached != null) {
            me = Map<String, dynamic>.from(jsonDecode(cached) as Map);
          } else {
            await _clear();
          }
        } else {
          await _clear(notice: e.message);
        }
      }
    }
    ready = true;
    notifyListeners();
  }

  void _loadSavedInfo(SharedPreferences prefs) {
    final raw = prefs.getString('appinfo');
    if (raw == null) return;
    try {
      info = AppInfo.fromJson(Map<String, dynamic>.from(jsonDecode(raw) as Map));
    } catch (_) {}
  }

  /// Server se app-info lo (bina login ke chalta hai). Net na ho to pichla hi rehta hai.
  Future<void> refreshInfo() async {
    try {
      final r = await api.get('app-info/');
      final prefs = _prefs ?? await SharedPreferences.getInstance();
      await prefs.setString('appinfo', jsonEncode(r));
      info = AppInfo.fromJson(r);
      notifyListeners();
    } catch (_) {}
  }

  /// Zaban badlo (Roman Urdu / English). Shell naye sire se banti hai, is liye sab screens naye text mein.
  Future<void> setLang(String code) async {
    final c = code == 'en' ? 'en' : 'ur';
    if (c == lang) return;
    lang = c;
    Lang.code = c;
    final prefs = _prefs ?? await SharedPreferences.getInstance();
    await prefs.setString('lang', c);
    notifyListeners();
  }

  /// Phone mein rakhe hue purane jawab (offline cache) ka andaza (bytes).
  Future<int> cacheBytes() async {
    final prefs = _prefs ?? await SharedPreferences.getInstance();
    var n = 0;
    for (final k in prefs.getKeys().where((k) => k.startsWith('c:'))) {
      n += (prefs.getString(k) ?? '').length;
    }
    return n;
  }

  /// Offline cache saaf (login, naam, zaban, downloaded PDF waise hi rehte hain).
  Future<void> clearCache() async {
    final prefs = _prefs ?? await SharedPreferences.getInstance();
    for (final k in prefs.getKeys().where((k) => k.startsWith('c:')).toList()) {
      await prefs.remove(k);
    }
    libraryChanged();
  }

  Future<void> login(String username, String password) async {
    final r = await api.post('login/', body: {'username': username.trim(), 'password': password});
    await _accept(r);
  }

  Future<void> register(String username, String password, String password2, String schoolName) async {
    final r = await api.post('register/', body: {
      'username': username.trim(),
      'password': password,
      'password2': password2,
      'school_name': schoolName.trim(),
    });
    await _accept(r);
  }

  /// Server se aaya naya "me" (naam, school badla) mehfooz karke sab screens ko batao.
  Future<void> applyMe(Map<String, dynamic> m) async {
    me = Map<String, dynamic>.from(m);
    final prefs = _prefs ?? await SharedPreferences.getInstance();
    await prefs.setString('me', jsonEncode(me));
    notifyListeners();
  }

  /// Password badlo. Server is phone ke liye naya token deta hai (baqi phones logout ho jate hain).
  Future<void> changePassword(String oldPw, String newPw, String newPw2) async {
    final r = await api.post('password/', body: {'old_password': oldPw, 'new_password': newPw, 'new_password2': newPw2});
    await _accept(r);
  }

  /// Account delete (server policy ke mutabiq), phir login screen.
  Future<void> deleteAccount(String password) async {
    await api.post('delete-account/', body: {'password': password, 'confirm': true});
    await _clear(notice: 'Aap ka account delete ho gaya.');
  }

  Future<void> logout() async {
    try {
      final pt = await PushService.instance.tokenForLogout(); // sirf is phone ka token hatega
      await api.post('logout/', body: pt == null ? null : {'push_token': pt});
    } catch (_) {}
    await _clear();
  }

  Future<void> _accept(Map<String, dynamic> r) async {
    token = r['token'] as String;
    api.token = token;
    me = Map<String, dynamic>.from(r['me'] as Map);
    notice = null;
    final prefs = _prefs ?? await SharedPreferences.getInstance();
    await prefs.setString('token', token!);
    await prefs.setString('me', jsonEncode(me));
    notifyListeners();
    unawaited(PushService.instance.onLogin(api));
  }

  void _expired() {
    _clear(notice: 'Aap ka session khatam ho gaya, dobara login karein.');
  }

  Future<void> _clear({String? notice}) async {
    token = null;
    me = null;
    api.token = null;
    unawaited(PushService.instance.forget()); // purane user ke alert is phone par na aayen
    this.notice = notice;
    final prefs = _prefs ?? await SharedPreferences.getInstance();
    await prefs.remove('token');
    await prefs.remove('me');
    for (final k in prefs.getKeys().where((k) => k.startsWith('c:')).toList()) {
      await prefs.remove(k); // doosra user purana data na dekhe
    }
    await Downloads.clearAll(); // doosre user ke paper ki PDF is phone par na rahen
    notifyListeners();
  }
}

/// Widget tree mein AppState tak pahunchne ka raasta: AppScope.of(context).
class AppScope extends InheritedNotifier<AppState> {
  const AppScope({super.key, required AppState state, required super.child}) : super(notifier: state);

  static AppState of(BuildContext context) {
    final scope = context.dependOnInheritedWidgetOfExactType<AppScope>();
    assert(scope != null, 'AppScope nahi mila');
    return scope!.notifier!;
  }
}
