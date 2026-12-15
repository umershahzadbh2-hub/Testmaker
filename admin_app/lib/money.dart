import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:share_plus/share_plus.dart';
import 'main.dart';

class Money extends StatefulWidget {
  const Money({super.key});
  @override
  State<Money> createState() => _MoneyState();
}

class _MoneyState extends State<Money> {
  Map<String, dynamic>? d;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    try {
      final r = await api('owner/money/');
      if (mounted) setState(() => d = r);
    } catch (e) {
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
    final v = await ask(context, renew ? 'Renew ${s['school']}?' : 'Remind ${s['school']}?',
        renew ? ['Amount received (empty = ${s['price']})'] : []);
    if (v == null) return;
    try {
      await api('owner/subs/${s['id']}/$a/', renew ? {'amount': v[0]} : {});
      say(renew ? 'Renewed.' : 'Reminder sent.');
      load();
    } catch (e) {
      say(e);
    }
  }

  Widget list(List<Widget> items) => items.isEmpty
      ? const Center(child: Text('Nothing here yet.'))
      : ListView(padding: const EdgeInsets.all(8), children: items);

  @override
  Widget build(BuildContext context) {
    final months = (d?['months'] ?? []) as List;
    final top = months.fold<num>(1, (m, x) => x['amount'] > m ? x['amount'] : m);
    return DefaultTabController(
      length: 4,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Money'),
          actions: [IconButton(onPressed: export, icon: const Icon(Icons.download), tooltip: 'Export CSV')],
          bottom: const TabBar(
            labelColor: Colors.white,
            unselectedLabelColor: Colors.white70,
            tabs: [Tab(text: 'Expiring'), Tab(text: 'Payments'), Tab(text: 'Chart'), Tab(text: 'Referrals')],
          ),
        ),
        body: d == null
            ? const Center(child: CircularProgressIndicator())
            : TabBarView(children: [
                list([
                  for (final s in d!['expiring'])
                    Card(child: ListTile(
                      title: Text(s['school']),
                      subtitle: Text('${s['plan']}  •  ${s['expired'] ? 'Expired' : 'Expires'} ${s['expires']}'),
                      trailing: PopupMenuButton<String>(
                          onSelected: (a) => act(s, a),
                          itemBuilder: (_) => const [
                                PopupMenuItem(value: 'renew', child: Text('Renew')),
                                PopupMenuItem(value: 'remind', child: Text('Send reminder')),
                              ]),
                    )),
                ]),
                list([
                  for (final p in d!['payments'])
                    Card(child: ListTile(
                        title: Text('${p['school']}  •  Rs ${p['amount']}'),
                        subtitle: Text('${p['date']}  ${p['plan']}  (${p['source']})'))),
                ]),
                list([
                  for (final m in months)
                    ListTile(
                      title: Text('${m['month']}  •  Rs ${m['amount']}'),
                      subtitle: LinearProgressIndicator(value: m['amount'] / top, minHeight: 12),
                    ),
                ]),
                list([
                  for (final r in d!['referrals'])
                    Card(child: ListTile(
                        title: Text('${r['from']} → ${r['to']}'),
                        subtitle: Text('${r['date']}  ${r['status']}  ${r['days']} reward days'))),
                ]),
              ]),
      ),
    );
  }
}
