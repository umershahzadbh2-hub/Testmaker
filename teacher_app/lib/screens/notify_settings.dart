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
                                  ? 'Push is not included in this app'
                                  : (_allowed ? 'Notifications are on' : 'Notifications are off'),
                              style: Theme.of(context).textTheme.titleSmall,
                            ),
                            const SizedBox(height: 4),
                            Text(
                              !available
                                  ? 'This APK was built without Firebase. The app works fine, but you will not get alerts when questions are ready.'
                                  : (_allowed
                                      ? 'You will get an alert on your phone when your questions are ready or the request stops, even if the app is closed.'
                                      : 'You will not get alerts when questions are ready. Requests keep running; open the app to see progress.'),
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
              label: const Text('Turn on notifications'),
              style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
            ),
          ],
          const SizedBox(height: 20),
          Text('If alerts do not arrive on time', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          AppCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Some phones (Xiaomi, Oppo, Vivo, Realme, Samsung, Huawei) block alerts from closed apps to save battery. Do this:',
                  style: TextStyle(height: 1.4),
                ),
                const SizedBox(height: 10),
                for (final step in const [
                  'Open the app settings (button below).',
                  'Go to Battery and choose "Unrestricted" / "No restrictions".',
                  'Xiaomi/Oppo/Vivo: turn on "Autostart" or "Allow background activity".',
                  'In Recent apps, lock this app so it is not cleared.',
                  'In Notifications, keep "Question updates" on and set Importance to "High".',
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
                      label: const Text('App settings'),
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
