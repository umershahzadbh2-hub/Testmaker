import 'dart:async';
import 'dart:io';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/material.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../screens/job_screen.dart';
import '../screens/review_screen.dart';
import '../theme.dart';
import 'api.dart';
import 'app_state.dart';

/// Poori app ke liye: notification tap par screen kholne aur foreground banner dikhane ke liye.
final GlobalKey<NavigatorState> rootNavigatorKey = GlobalKey<NavigatorState>();
final GlobalKey<ScaffoldMessengerState> rootMessengerKey = GlobalKey<ScaffoldMessengerState>();

/// Server (T11) ke push ka ek hi darwaza. Firebase ka secret (google-services.json) build mein na ho
/// to `available` false rehta hai aur app bina push ke bilkul theek chalti hai.
class PushService {
  PushService._();
  static final PushService instance = PushService._();

  /// Server ke teacher_push.CHANNEL_ID wala. Android 8+ mein 'Kaam ke updates' naam se dikhta hai.
  static const String channelId = 'kaam_updates';

  bool available = false;
  AppState? _state;
  final FlutterLocalNotificationsPlugin _local = FlutterLocalNotificationsPlugin();
  final List<StreamSubscription<dynamic>> _subs = [];
  Map<String, dynamic>? _pending; // tap ho chuka, par app abhi login/ready nahi
  String? _token;
  bool _registering = false;

  /// main() mein, runApp se pehle. Kuch bhi fail ho to app phir bhi shuru hoti hai.
  Future<void> init() async {
    try {
      await Firebase.initializeApp().timeout(const Duration(seconds: 10));
    } catch (_) {
      available = false; // google-services.json nahi (ya Firebase theek nahi): push band
      return;
    }
    available = true;
    try {
      await _local.initialize(const InitializationSettings(android: AndroidInitializationSettings('@mipmap/ic_launcher')));
      final android = _local.resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>();
      await android?.createNotificationChannel(const AndroidNotificationChannel(
        channelId,
        'Kaam ke updates',
        description: 'Sawal banne ka kaam khatam ya ruk jane ki ittila',
        importance: Importance.high,
      ));
    } catch (_) {}
    try {
      final fm = FirebaseMessaging.instance;
      _subs.add(FirebaseMessaging.onMessage.listen(_onForeground));
      _subs.add(FirebaseMessaging.onMessageOpenedApp.listen((m) => _open(m.data)));
      _subs.add(fm.onTokenRefresh.listen((t) {
        _token = t;
        _saveToken(t);
        final s = _state;
        if (s != null && s.loggedIn) _send(s.api, t);
      }));
      final first = await fm.getInitialMessage(); // app band thi aur notification se khuli
      if (first != null) _pending = Map<String, dynamic>.from(first.data);
    } catch (_) {}
  }

  void bind(AppState state) => _state = state;

  // ---------------------------------------------------------------- token
  Future<String?> _savedToken() async {
    if (_token != null) return _token;
    final prefs = await SharedPreferences.getInstance();
    return _token = prefs.getString('push_token');
  }

  Future<void> _saveToken(String t) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('push_token', t);
  }

  /// Logout par server ko batane ke liye: is phone ka token (na ho to null).
  Future<String?> tokenForLogout() async => available ? _savedToken() : null;

  /// Login ke baad (aur har dafa app login ke sath khule): token server ko do ya refresh karo.
  Future<void> onLogin(Api api) async {
    if (!available || _registering) return;
    _registering = true;
    try {
      final t = await FirebaseMessaging.instance.getToken();
      if (t == null || t.isEmpty) return;
      _token = t;
      await _saveToken(t);
      await _send(api, t);
    } catch (_) {
      // net/Google ka masla: agli dafa dobara koshish hogi, app par koi asar nahi
    } finally {
      _registering = false;
    }
  }

  Future<void> _send(Api api, String t) async {
    try {
      var device = 'Android ${Platform.operatingSystemVersion}';
      if (device.length > 60) device = device.substring(0, 60);
      await api.post('push-token/', body: {'token': t, 'device': device});
    } catch (_) {}
  }

  /// Logout / session khatam: is phone ka FCM token bekaar kar do, taake purane user ke alert na aayen.
  Future<void> forget() async {
    _pending = null;
    if (!available) return;
    try {
      await FirebaseMessaging.instance.deleteToken();
    } catch (_) {}
    _token = null;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove('push_token');
    } catch (_) {}
  }

  // ---------------------------------------------------------------- permission
  /// Android 13+ mein notification ki ijazat. true = mil gayi (ya purane Android par zaroorat nahi).
  Future<bool> notificationsAllowed() async {
    if (!available) return false;
    try {
      final android = _local.resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>();
      return (await android?.areNotificationsEnabled()) ?? true;
    } catch (_) {
      return true;
    }
  }

  Future<bool> requestPermission() async {
    if (!available) return false;
    try {
      final r = await FirebaseMessaging.instance.requestPermission();
      return r.authorizationStatus == AuthorizationStatus.authorized ||
          r.authorizationStatus == AuthorizationStatus.provisional;
    } catch (_) {
      return false;
    }
  }

  /// Shell khulte hi: pehli dafa saaf wajah bata kar ijazat mango, phir agar koi tap pending ho to kholo.
  Future<void> onShellReady(BuildContext context) async {
    if (!available) return;
    final prefs = await SharedPreferences.getInstance();
    if (!(prefs.getBool('push_asked') ?? false) && !(await notificationsAllowed())) {
      if (!context.mounted) return;
      await prefs.setBool('push_asked', true); // sirf ek dafa poochte hain; baad mein Account > Notifications
      final yes = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          icon: const Icon(Icons.notifications_active_rounded, color: AppColors.orange, size: 36),
          title: const Text('Notification chalu karein?'),
          content: const Text(
              'Sawal banne ka kaam khatam ho to aap ko phone par ittila mil jaye, chahe app band ho. '
              'Aap ke sawal ya kitab ki maloomat notification mein nahi bheji jati.'),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Abhi nahi')),
            FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Haan, chalu karein')),
          ],
        ),
      );
      if (yes == true) await requestPermission();
    } else {
      await prefs.setBool('push_asked', true);
    }
    consumePending();
  }

  // ---------------------------------------------------------------- messages
  void _onForeground(RemoteMessage m) {
    final messenger = rootMessengerKey.currentState;
    final s = _state;
    if (s == null || !s.loggedIn) return;
    s.libraryChanged(); // Home ke chal rahe jobs foran taaza ho jayen
    if (messenger == null) return;
    final n = m.notification;
    final title = n?.title ?? 'Naya update';
    final body = n?.body ?? '';
    final data = Map<String, dynamic>.from(m.data);
    messenger
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(
        behavior: SnackBarBehavior.floating,
        duration: const Duration(seconds: 8),
        backgroundColor: AppColors.navy,
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title, style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700)),
            if (body.isNotEmpty) Text(body, style: const TextStyle(color: Colors.white70)),
          ],
        ),
        action: SnackBarAction(label: 'Dekhein', textColor: AppColors.orange, onPressed: () => _open(data)),
      ));
  }

  void _open(Map<String, dynamic> data) {
    _pending = Map<String, dynamic>.from(data);
    consumePending();
  }

  /// Pending tap ko tab kholo jab login ho aur navigator tayyar ho; warna pending hi rehne do
  /// (login ke baad Shell dobara bulata hai). Login na ho to tap bekaar.
  void consumePending() {
    final data = _pending;
    if (data == null) return;
    final s = _state;
    final nav = rootNavigatorKey.currentState;
    if (s == null || !s.ready) return; // abhi shuru ho rahi hai
    if (!s.loggedIn) {
      _pending = null;
      return;
    }
    if (nav == null) return;
    _pending = null;
    final jobId = int.tryParse('${data['job_id'] ?? ''}');
    if (jobId == null) return;
    final type = '${data['type'] ?? ''}';
    nav.push<void>(MaterialPageRoute(
      builder: (_) => type == 'job_failed'
          ? JobScreen(jobId: jobId) // fail par asli kaam 'Dobara koshish' hai
          : ReviewScreen(jobId: jobId, title: 'Review'),
    ));
  }
}
