import 'package:app_settings/app_settings.dart';
import 'package:flutter/material.dart';

import '../services/push.dart';
import '../theme.dart';
import '../widgets.dart';

/// Account > Notifications: ijazat ki halat, chalu karne ka button aur battery help.
class NotifySettingsScreen extends StatefulWidget {
  const NotifySettingsScreen({super.key});

  @override
  State<NotifySettingsScreen> createState() => _NotifySettingsScreenState();
}

class _NotifySettingsScreenState extends State<NotifySettingsScreen> with WidgetsBindingObserver {
  final PushService _push = PushService.instance;
  bool _loading = true;
  bool _allowed = false;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _refresh();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _refresh(); // settings se wapas aaye
  }

  Future<void> _refresh() async {
    final ok = await _push.notificationsAllowed();
    if (!mounted) return;
    setState(() {
      _allowed = ok;
      _loading = false;
    });
  }

  Future<void> _enable() async {
    setState(() => _busy = true);
    var ok = await _push.requestPermission();
    if (!ok) {
      // Android do dafa inkar ke baad dobara nahi poochta: seedha phone ki settings kholo
      await AppSettings.openAppSettings(type: AppSettingsType.notification);
      ok = await _push.notificationsAllowed();
    }
    if (!mounted) return;
    setState(() {
      _allowed = ok;
      _busy = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    final available = _push.available;
    return Scaffold(
      appBar: AppBar(title: const Text('Notifications')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          AppCard(
            child: _loading
                ? const SkeletonBox(height: 56)
                : Row(
                    children: [
                      Icon(
                        !available
                            ? Icons.cloud_off_rounded
                            : (_allowed ? Icons.notifications_active_rounded : Icons.notifications_off_rounded),
                        color: !available ? AppColors.muted : (_allowed ? AppColors.ok : AppColors.danger),
                        size: 32,
                      ),
                      const SizedBox(width: 14),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              !available
                                  ? 'Is app mein push shamil nahi'
                                  : (_allowed ? 'Notification chalu hain' : 'Notification band hain'),
                              style: Theme.of(context).textTheme.titleSmall,
                            ),
                            const SizedBox(height: 4),
                            Text(
                              !available
                                  ? 'Yeh APK Firebase ke bagair bani hai. App theek chalti hai, bas sawal tayyar hone ki ittila nahi aayegi.'
                                  : (_allowed
                                      ? 'Sawal banne ka kaam khatam ya ruk jaye to phone par ittila aayegi, chahe app band ho.'
                                      : 'Sawal tayyar hone ki ittila nahi aayegi. Kaam phir bhi chalta rahega; app khol kar progress dekh sakte hain.'),
                              style: const TextStyle(color: AppColors.muted, fontSize: 13),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
          ),
          if (available && !_loading && !_allowed) ...[
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: _busy ? null : _enable,
              icon: const Icon(Icons.notifications_active_rounded),
              label: const Text('Notification chalu karein'),
              style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
            ),
          ],
          const SizedBox(height: 20),
          Text('Ittila time par na aaye to', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          AppCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Kuch phones (Xiaomi, Oppo, Vivo, Realme, Samsung, Huawei) battery bachane ke liye band app ki ittila rok dete hain. Yeh karein:',
                  style: TextStyle(height: 1.4),
                ),
                const SizedBox(height: 10),
                for (final step in const [
                  'App ki settings kholein (neeche button).',
                  'Battery par jayein aur "Unrestricted" / "Koi pabandi nahi" chunein.',
                  'Xiaomi/Oppo/Vivo: "Autostart" ya "Background mein chalne dein" on karein.',
                  'Recent apps mein is app par lock (taala) laga dein, taake saaf na ho.',
                  'Notification mein "Kaam ke updates" ko on rakhein aur Importance "High" rakhein.',
                ])
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text('•  ', style: TextStyle(color: AppColors.orange, fontWeight: FontWeight.w700)),
                        Expanded(child: Text(step, style: const TextStyle(height: 1.35))),
                      ],
                    ),
                  ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    OutlinedButton.icon(
                      onPressed: () => AppSettings.openAppSettings(type: AppSettingsType.settings),
                      icon: const Icon(Icons.battery_charging_full_rounded),
                      label: const Text('App ki settings'),
                    ),
                    OutlinedButton.icon(
                      onPressed: () => AppSettings.openAppSettings(type: AppSettingsType.notification),
                      icon: const Icon(Icons.notifications_rounded),
                      label: const Text('Notification settings'),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
