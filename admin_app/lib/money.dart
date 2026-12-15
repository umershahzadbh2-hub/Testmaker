import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:share_plus/share_plus.dart';
import 'main.dart';
import 'theme.dart';
import 'widgets.dart';

class Money extends StatefulWidget {
  const Money({super.key});
  @override
  State<Money> createState() => _MoneyState();
}

class _MoneyState extends State<Money> {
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
      final r = await api('owner/money/');
      if (mounted) setState(() => d = r);
    } catch (e) {
      if (mounted && d == null) setState(() => error = '$e');
      say(e);
    }
  }

  Future<void> export() async {
    try {
      final r = await api('owner/export/');
      await Share.shareXFiles([XFile.fromData(utf8.encode('\uFEFF${r['csv']}'), mimeType: 'text/csv')],
          fileNameOverrides: ['payments.csv']);
    } catch (e) {
      say(e);
    }
  }

  Future<void> act(Map s, String a) async {
    final renew = a == 'renew';
    var v = <String>[];
    if (renew) {
      final typed = await ask(context, 'Renew ${s['school']}?', ['Amount received (empty = ${s['price']})']);
      if (typed == null) return;
      v = typed;
    } else if (!await confirm(context, 'Send reminder?', message: s['school'], action: 'Send')) {
      return;
    }
    try {
      await api('owner/subs/${s['id']}/$a/', renew ? {'amount': v[0]} : {});
      say(renew ? 'Renewed.' : 'Reminder sent.');
      load();
    } catch (e) {
      say(e);
    }
  }

  Widget list(List<Widget> items) => items.isEmpty
      ? const Message('Nothing here yet.')
      : ListView(padding: const EdgeInsets.all(14), children: items);

  @override
  Widget build(BuildContext context) {
    final months = (d?['months'] ?? []) as List;
    final top = months.fold<num>(1, (m, x) => x['amount'] > m ? x['amount'] : m);
    return DefaultTabController(
      length: 4,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Money'),
          actions: [IconButton(onPressed: export, icon: const Icon(Icons.download_outlined), tooltip: 'Export CSV')],
          bottom: const TabBar(
            labelColor: Colors.white,
            unselectedLabelColor: Colors.white70,
            indicatorColor: AppColors.orange,
            indicatorWeight: 3,
            tabs: [Tab(text: 'Expiring'), Tab(text: 'Payments'), Tab(text: 'Chart'), Tab(text: 'Referrals')],
          ),
        ),
        body: d == null
            ? (error != null
                ? Message(error!, icon: Icons.cloud_off_outlined, onRetry: load)
                : const Center(child: CircularProgressIndicator()))
            : TabBarView(children: [
                list([
                  for (final s in d!['expiring'])
                    Tile(
                      icon: Icons.event_outlined,
                      color: s['expired'] ? AppColors.danger : AppColors.orange,
                      title: s['school'],
                      subtitle: '${s['plan']}  •  ${s['expired'] ? 'Expired' : 'Expires'} ${s['expires']}',
                      trailing: PopupMenuButton<String>(
                          onSelected: (a) => act(s, a),
                          itemBuilder: (_) => const [
                                PopupMenuItem(value: 'renew', child: Text('Renew')),
                                PopupMenuItem(value: 'remind', child: Text('Send reminder')),
                              ]),
                    ),
                ]),
                list([
                  for (final p in d!['payments'])
                    Tile(
                        icon: Icons.receipt_long_outlined,
                        title: p['school'],
                        subtitle: '${p['date']}  •  ${p['plan']}  (${p['source']})',
                        trailing: Text('Rs ${p['amount']}',
                            style: const TextStyle(color: AppColors.ok, fontWeight: FontWeight.w800))),
                ]),
                list([
                  for (final m in months)
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
                            Text('${m['month']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                            Text('Rs ${m['amount']}', style: const TextStyle(fontWeight: FontWeight.w800)),
                          ]),
                          const SizedBox(height: 8),
                          LinearProgressIndicator(
                              value: m['amount'] / top, minHeight: 10, borderRadius: BorderRadius.circular(8)),
                        ]),
                      ),
                    ),
                ]),
                list([
                  for (final r in d!['referrals'])
                    Tile(
                        icon: Icons.card_giftcard_outlined,
                        color: AppColors.orange,
                        title: '${r['from']} → ${r['to']}',
                        subtitle: '${r['date']}  •  ${r['status']}  •  ${r['days']} reward days'),
                ]),
              ]),
      ),
    );
  }
}
