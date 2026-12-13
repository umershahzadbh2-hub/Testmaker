import 'dart:async';
import 'dart:ui' show PlatformDispatcher;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import 'l10n.dart';
import 'screens/login.dart';
import 'screens/shell.dart';
import 'screens/update_screen.dart';
import 'services/app_state.dart';
import 'services/push.dart';
import 'services/server_config.dart';
import 'theme.dart';

// Naam/ID workflow se ek hi jagah (env) badalte hain; yahan sirf screen par dikhne wala naam.
Future<void> main() async {
  // Global error handler: koi bhi bey-khabar galti app ko girane ya laal screen dikhane ke bajaye saaf message par aaye.
  // Log mein sirf galti ki qism likhte hain (token/password/jawab ka matn kabhi nahi).
  runZonedGuarded<Future<void>>(() async {
    WidgetsFlutterBinding.ensureInitialized();
    FlutterError.onError = (details) {
      FlutterError.presentError(details);
      debugPrint('flutter error: ${details.exception.runtimeType}');
    };
    PlatformDispatcher.instance.onError = (error, stack) {
      debugPrint('platform error: ${error.runtimeType}');
      return true;
    };
    ErrorWidget.builder = (details) => const _FriendlyError();
    await ServerConfig.load(); // login screen se badla hua server link (agar ho)
    await PushService.instance.init(); // Firebase na ho to chup-chap band, app phir bhi chalti hai
    runApp(const TeacherApp());
  }, (error, stack) {
    debugPrint('uncaught error: ${error.runtimeType}');
  });
}

/// Kisi widget ke build mein galti ho to laal/grey screen ke bajaye yeh.
class _FriendlyError extends StatelessWidget {
  const _FriendlyError();

  @override
  Widget build(BuildContext context) {
    return Directionality(
      textDirection: TextDirection.ltr,
      child: Material(
        color: AppColors.bg,
        child: Center(
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(Icons.error_outline_rounded, size: 40, color: AppColors.muted),
                const SizedBox(height: 8),
                Text(tr('Yeh hissa nahi khul saka. Peeche ja kar dobara koshish karein.'),
                    textAlign: TextAlign.center, style: const TextStyle(color: AppColors.muted, fontSize: 14)),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class TeacherApp extends StatefulWidget {
  const TeacherApp({super.key});

  @override
  State<TeacherApp> createState() => _TeacherAppState();
}

class _TeacherAppState extends State<TeacherApp> {
  final AppState _state = AppState();

  @override
  void initState() {
    super.initState();
    PushService.instance.bind(_state);
    _state.init();
  }

  @override
  void dispose() {
    _state.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AppScope(
      state: _state,
      child: MaterialApp(
        title: 'Teacher App',
        navigatorKey: rootNavigatorKey,
        scaffoldMessengerKey: rootMessengerKey,
        debugShowCheckedModeBanner: false,
        theme: buildTheme(),
        // Bade font (phone ki setting) par bhi layout na tootay: 1.3 se zyada nahi badhta
        builder: (context, child) {
          final mq = MediaQuery.of(context);
          return MediaQuery(
            data: mq.copyWith(textScaler: mq.textScaler.clamp(minScaleFactor: 0.9, maxScaleFactor: 1.3)),
            child: child ?? const SizedBox.shrink(),
          );
        },
        home: ListenableBuilder(
          listenable: _state,
          builder: (context, _) {
            Widget page;
            if (!_state.ready) {
              page = const _Splash(key: ValueKey('splash'));
            } else if (_state.info.mustUpdate) {
              page = const UpdateScreen(key: ValueKey('update'));
            } else if (_state.loggedIn) {
              page = Shell(key: ValueKey('shell-${_state.lang}'));
            } else {
              page = LoginScreen(key: ValueKey('login-${_state.lang}'));
            }
            return AnimatedSwitcher(duration: const Duration(milliseconds: 250), child: page);
          },
        ),
      ),
    );
  }
}

class _Splash extends StatelessWidget {
  const _Splash({super.key});

  @override
  Widget build(BuildContext context) {
    return const Scaffold(
      backgroundColor: AppColors.navy,
      body: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.school_rounded, size: 72, color: AppColors.orange),
            SizedBox(height: 16),
            Text('Teacher App', style: TextStyle(color: Colors.white, fontSize: 22, fontWeight: FontWeight.w600)),
            SizedBox(height: 24),
            SizedBox(width: 28, height: 28, child: CircularProgressIndicator(strokeWidth: 3, color: AppColors.orange)),
          ],
        ),
      ),
    );
  }
}
