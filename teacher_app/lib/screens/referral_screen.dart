import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:share_plus/share_plus.dart';

import '../format.dart';
import '../l10n.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';

/// School admin: apna referral code, share link aur bulaye hue schools.
class ReferralScreen extends StatefulWidget {
  const ReferralScreen({super.key});

  @override
  State<ReferralScreen> createState() => _ReferralScreenState();
}

class _ReferralScreenState extends State<ReferralScreen> {
  late AppState _s;
  bool _started = false;
  Map<String, dynamic>? _data;
  bool _offline = false;
  String? _error;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _s = AppScope.of(context);
      _load();
    }
  }

  Future<void> _load() async {
    if (_error != null) setState(() => _error = null);
    try {
      final r = await _s.getCached('referral', 'referral/');
      if (!mounted) return;
      setState(() {
        _data = r.data;
        _offline = r.offline;
        _error = null;
      });
    } catch (e) {
      if (mounted) setState(() => _error = errText(e));
    }
  }

  void _copy(String text) {
    Clipboard.setData(ClipboardData(text: text));
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr('Copy ho gaya.', 'Copied.'))));
  }

  Future<void> _share(Map<String, dynamic> d) async {
    final en = 'Make exam papers with Test Maker. Sign up with my referral code ${d['code']}: ${d['link']}';
    final ur = 'Test Maker se exam paper banayein. Mere referral code ${d['code']} se signup karein: ${d['link']}';
    await Share.share(tr(ur, en));
  }

  String _status(Map r) => switch (r['status']) {
        'pending' => tr('Payment ka intezar', 'Waiting for payment'),
        'rewarded' => tr('Reward mil gaya', 'Reward received'),
        _ => tr('Reward nahi diya gaya', 'No reward'),
      };

  Color _statusColor(Map r) => switch (r['status']) {
        'pending' => AppColors.orange,
        'rewarded' => AppColors.ok,
        _ => AppColors.muted,
      };

  Widget _content(Map<String, dynamic> d) {
    final days = asInt(d['reward_days']);
    final list = (d['referrals'] as List? ?? []).map((e) => Map<String, dynamic>.from(e as Map)).toList();
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.all(16),
      children: [
        if (_offline) ...[const OfflineBanner(), const SizedBox(height: 12)],
        Container(
          padding: const EdgeInsets.all(20),
          decoration: BoxDecoration(color: AppColors.navy, borderRadius: BorderRadius.circular(kRadius)),
          child: Column(
            children: [
              const Icon(Icons.card_giftcard_rounded, color: AppColors.orange, size: 40),
              const SizedBox(height: 10),
              if (days > 0)
                Text(
                  tr('Doosre school ko bulayein. Unki pehli payment par aap ko $days din free milenge.',
                      'Invite another school. You get $days free days when they make their first payment.'),
                  textAlign: TextAlign.center,
                  style: const TextStyle(color: Colors.white, height: 1.4),
                ),
              const SizedBox(height: 16),
              Text(tr('Aap ka code', 'Your code'), style: const TextStyle(color: Colors.white70, fontSize: 12)),
              SelectableText(
                '${d['code']}',
                style: const TextStyle(color: Colors.white, fontSize: 30, fontWeight: FontWeight.w800, letterSpacing: 3),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        FilledButton.icon(
          onPressed: () => _share(d),
          icon: const Icon(Icons.share_rounded),
          label: Text(tr('Link bhejein', 'Share invite link')),
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: OutlinedButton.icon(
                onPressed: () => _copy('${d['code']}'),
                icon: const Icon(Icons.copy_rounded),
                label: Text(tr('Code copy', 'Copy code')),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: OutlinedButton.icon(
                onPressed: () => _copy('${d['link']}'),
                icon: const Icon(Icons.link_rounded),
                label: Text(tr('Link copy', 'Copy link')),
              ),
            ),
          ],
        ),
        const SizedBox(height: 16),
        StatCard(icon: Icons.school_rounded, label: tr('Bulaye gaye school', 'Schools invited'), value: '${asInt(d['invited'])}'),
        const SizedBox(height: 8),
        StatCard(
            icon: Icons.check_circle_rounded,
            color: AppColors.ok,
            label: tr('Payment kar chuke', 'Paid'),
            value: '${asInt(d['paid'])}'),
        const SizedBox(height: 8),
        StatCard(
            icon: Icons.event_available_rounded,
            color: AppColors.orange,
            label: tr('Kamaye hue free din', 'Free days earned'),
            value: '${asInt(d['days_earned'])}'),
        const SizedBox(height: 16),
        if (list.isEmpty)
          Padding(
            padding: const EdgeInsets.all(20),
            child: Text(tr('Abhi koi school nahi aaya. Apna link bhejein.', 'No schools yet. Share your link.'),
                textAlign: TextAlign.center, style: const TextStyle(color: AppColors.muted)),
          ),
        for (final r in list) ...[
          AppCard(
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('${r['school']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                      const SizedBox(height: 3),
                      Text(_status(r), style: TextStyle(color: _statusColor(r), fontSize: 13)),
                    ],
                  ),
                ),
                if (asInt(r['reward_days']) > 0)
                  Text('+${asInt(r['reward_days'])} ${tr('din', 'days')}',
                      style: const TextStyle(color: AppColors.ok, fontWeight: FontWeight.w700)),
              ],
            ),
          ),
          const SizedBox(height: 8),
        ],
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final d = _data;
    return Scaffold(
      appBar: AppBar(title: const Text('Referral')),
      body: d != null
          ? RefreshIndicator(onRefresh: _load, child: _content(d))
          : _error != null
              ? ErrorState(message: _error!, onRetry: _load)
              : const Center(child: CircularProgressIndicator()),
    );
  }
}
