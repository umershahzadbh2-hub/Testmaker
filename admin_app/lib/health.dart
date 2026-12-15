import 'package:flutter/material.dart';
import 'main.dart';
import 'theme.dart';
import 'widgets.dart';

class Health extends StatefulWidget {
  const Health({super.key});
  @override
  State<Health> createState() => _HealthState();
}

class _HealthState extends State<Health> {
  Map<String, dynamic>? d;

  String? error;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    if (error != null) setState(() => error = null);
    try {
      final r = await api('owner/health/');
      if (mounted) setState(() => d = r);
    } catch (e) {
      if (mounted && d == null) setState(() => error = '$e');
      say(e);
    }
  }

  Widget row(String title, String value, bool ok) => Tile(
      icon: ok ? Icons.check_circle_outline : Icons.warning_amber_rounded,
      color: ok ? AppColors.ok : AppColors.orange,
      title: title,
      subtitle: value);

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Server health'), actions: [
          IconButton(onPressed: load, icon: const Icon(Icons.refresh_rounded)),
        ]),
        body: d == null
            ? (error != null
                ? Message(error!, icon: Icons.cloud_off_outlined, onRetry: load)
                : const Center(child: CircularProgressIndicator()))
            : ListView(padding: const EdgeInsets.all(14), children: [
                row('Storage', '${d!['disk_used_percent']}% used, ${d!['disk_free_gb']} GB free', d!['disk_used_percent'] < 85),
                row('Failed AI requests', '${d!['failed_day']} in 24 hours, ${d!['failed_week']} in 7 days', d!['failed_day'] == 0),
                row('Stuck requests', '${d!['stuck']}', d!['stuck'] == 0),
                row('Global Gemini key', d!['global_key'] ? 'Set' : 'Not set', d!['global_key']),
                row('Push notifications', d!['push'] ? 'Configured' : 'Not configured', d!['push']),
                if (d!['errors'].isNotEmpty) const SectionTitle('Recent errors'),
                for (final e in d!['errors'])
                  Tile(
                      icon: Icons.error_outline,
                      color: AppColors.danger,
                      title: '${e['school']}  •  ${e['book']}',
                      subtitle: '${e['date']}\n${e['message']}'),
              ]),
      );
}
