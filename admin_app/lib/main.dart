import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import 'books.dart';
import 'health.dart';
import 'money.dart';
import 'theme.dart';

late SharedPreferences prefs;
final nav = GlobalKey<NavigatorState>();
final msg = GlobalKey<ScaffoldMessengerState>();

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  prefs = await SharedPreferences.getInstance();
  runApp(MaterialApp(
      title: 'Test Maker Admin', theme: buildTheme(), navigatorKey: nav, scaffoldMessengerKey: msg,
      home: prefs.getString('token') == null ? const Login() : const Home()));
}

void say(Object m) => msg.currentState?.showSnackBar(SnackBar(content: Text('$m')));

void logout() {
  prefs.remove('token');
  nav.currentState?.pushAndRemoveUntil(MaterialPageRoute(builder: (_) => const Login()), (_) => false);
}

Future<Map<String, dynamic>> api(String path, [Map<String, dynamic>? body, String? method, int seconds = 25]) async {
  final token = prefs.getString('token');
  final url = Uri.parse('${prefs.getString('server')}/api/$path');
  final headers = {'Content-Type': 'application/json', if (token != null) 'Authorization': 'Bearer $token'};
  final http.Response r;
  final Map<String, dynamic> data;
  try {
    final req = http.Request(method ?? (body == null ? 'GET' : 'POST'), url)..headers.addAll(headers);
    if (body != null) req.body = jsonEncode(body);
    r = await http.Response.fromStream(await req.send().timeout(Duration(seconds: seconds)))
        .timeout(Duration(seconds: seconds));
    data = jsonDecode(utf8.decode(r.bodyBytes));
  } catch (_) {
    throw 'Could not reach the server.';
  }
  if (r.statusCode == 401) {
    if (token != null) logout();
    throw token == null ? 'Wrong username or password.' : 'Session expired. Please log in again.';
  }
  if (r.statusCode == 429) throw 'Too many tries. Wait a few minutes.';
  if (r.statusCode >= 500) throw 'Server error. Please try again.';
  if (r.statusCode == 403 && path == 'teacher/login/') throw 'This account is blocked.';
  if (r.statusCode >= 400) throw data['error'] ?? data['message'] ?? 'Error ${r.statusCode}';
  return data;
}

/// Chhota form dialog: OK par likhi hui values, Cancel par null.
Future<List<String>?> ask(BuildContext c, String title, List<String> labels, [List<String>? values]) {
  final ctl = [for (var i = 0; i < labels.length; i++) TextEditingController(text: values?[i])];
  return showDialog<List<String>>(
      context: c,
      builder: (c) => AlertDialog(
            scrollable: true,
            title: Text(title),
            content: Column(mainAxisSize: MainAxisSize.min, children: [
                for (var i = 0; i < labels.length; i++)
                  Padding(padding: const EdgeInsets.only(top: 8),
                      child: TextField(controller: ctl[i], decoration: InputDecoration(labelText: labels[i]))),
              ]),
            actions: [
              TextButton(onPressed: () => Navigator.pop(c), child: const Text('Cancel')),
              TextButton(onPressed: () => Navigator.pop(c, [for (final t in ctl) t.text.trim()]), child: const Text('OK')),
            ],
          ));
}

class Login extends StatefulWidget {
  const Login({super.key});
  @override
  State<Login> createState() => _LoginState();
}

class _LoginState extends State<Login> {
  final server = TextEditingController(text: prefs.getString('server') ?? 'https://');
  final user = TextEditingController(), pass = TextEditingController();
  bool busy = false;

  Future<void> submit() async {
    setState(() => busy = true);
    try {
      final base = server.text.trim().replaceAll(RegExp(r'/+$'), '');
      if (!base.startsWith('https://')) throw 'The server address must start with https://';
      await prefs.setString('server', base);
      await prefs.remove('token');
      final d = await api('teacher/login/', {'username': user.text.trim(), 'password': pass.text});
      await prefs.setString('token', d['token']);
      await api('owner/stats/'); // staff na ho to yahin rukay
      nav.currentState?.pushReplacement(MaterialPageRoute(builder: (_) => const Home()));
    } catch (e) {
      await prefs.remove('token');
      say(e);
    }
    if (mounted) setState(() => busy = false);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Test Maker Admin')),
        body: ListView(padding: const EdgeInsets.all(20), children: [
          TextField(controller: server, decoration: const InputDecoration(labelText: 'Server address')),
          const SizedBox(height: 12),
          TextField(controller: user, decoration: const InputDecoration(labelText: 'Username')),
          const SizedBox(height: 12),
          TextField(controller: pass, obscureText: true, decoration: const InputDecoration(labelText: 'Password')),
          const SizedBox(height: 20),
          FilledButton(onPressed: busy ? null : submit, child: Text(busy ? 'Please wait...' : 'Login')),
        ]),
      );
}

class Home extends StatefulWidget {
  const Home({super.key});
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> {
  int tab = 0, page = 1;
  String q = '';
  bool onlyInactive = false;
  Map<String, dynamic>? data;
  String? error;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    final asked = tab;
    setState(() => error = null);
    try {
      final d = await api(['owner/stats/', onlyInactive ? 'owner/inactive/' : 'owner/schools/?page=$page&q=${Uri.encodeQueryComponent(q)}', 'owner/plans/', 'owner/ai/'][asked]);
      final limit = prefs.getInt('ai_limit') ?? 0;
      if (asked == 0 && limit > 0) {
        final ai = await api('owner/ai/');
        d['over'] = [for (final s in ai['schools']) if (double.parse('${s['cost_pkr']}') > limit) s];
      }
      if (mounted && asked == tab) setState(() => data = d);
    } catch (e) {
      if (mounted) setState(() => error = '$e');
    }
  }

  Future<void> send(String path, Map<String, dynamic> body) async {
    try {
      await api(path, body);
      say('Saved.');
      load();
    } catch (e) {
      say(e);
    }
  }

  Future<void> givePlan(Map s) async {
    try {
      final plans = (await api('owner/plans/'))['items'] as List;
      if (!mounted) return;
      final p = await showModalBottomSheet<Map>(
          context: context,
          builder: (c) => ListView(shrinkWrap: true, children: [
                for (final p in plans.where((p) => p['is_active']))
                  ListTile(title: Text(p['name']), subtitle: Text('Rs ${p['price']}'), onTap: () => Navigator.pop(c, p)),
              ]));
      if (p == null || !mounted) return;
      final v = await ask(context, '${s['name']}: ${p['name']}', ['Days (empty = plan default)', 'Amount received (empty = price)']);
      if (v != null) send('owner/schools/${s['id']}/plan/', {'plan': p['id'], 'days': v[0], 'amount': v[1]});
    } catch (e) {
      say(e);
    }
  }

  Future<void> schoolMenu(Map s) async {
    final a = await showModalBottomSheet<String>(
        context: context,
        isScrollControlled: true,
        builder: (c) => SafeArea(
              child: ListView(shrinkWrap: true, children: [
                ListTile(title: Text(s['name']), subtitle: Text(
                    '${s['phone']} ${s['address']}\nTeachers/users: ${s['teachers']}  Books: ${s['books']}\n'
                    'Questions this month: ${s['questions_month']}  Key: ${s['has_key'] ? s['key_hint'] : 'global'}')),
                for (final x in [s['blocked'] ? 'Unblock school' : 'Block school', 'Users', 'Assign plan', 'Send message', 'Set Gemini key',
                    if (s['has_key']) ...['Test Gemini key', 'Remove Gemini key']])
                  ListTile(title: Text(x), onTap: () => Navigator.pop(c, x)),
              ]),
            ));
    if (!mounted || a == null) return;
    if (a == 'Assign plan') return givePlan(s);
    if (a == 'Block school' || a == 'Unblock school') {
      if (await ask(context, '$a: ${s['name']}?', []) != null) {
        await send('owner/schools/${s['id']}/block/', {'block': !s['blocked']});
      }
      return;
    }
    if (a == 'Send message') return notify(s['id']);
    if (a == 'Users') {
      await Navigator.push(context, MaterialPageRoute(builder: (_) => Users(s)));
      return;
    }
    if (a == 'Test Gemini key') {
      try {
        await api('owner/schools/${s['id']}/test-key/', {});
        say('The key works.');
      } catch (e) {
        say(e);
      }
      return;
    }
    final v = await ask(context, a, a == 'Set Gemini key' ? ['New key'] : []);
    if (v != null && (v.isEmpty || v[0].isNotEmpty)) {
      send('owner/schools/${s['id']}/key/', {'key': v.isEmpty ? '' : v[0]});
    }
  }

  Future<void> notify([int? school]) async {
    final v = await ask(context, school == null ? 'Message all schools' : 'Message this school', ['Title', 'Message']);
    if (v != null) send('owner/notify/', {'school': school, 'title': v[0], 'body': v[1]});
  }

  Future<void> setLimit() async {
    final v = await ask(context, 'AI cost alert', ['Monthly limit per school in Rs (0 = off)'],
        ['${prefs.getInt('ai_limit') ?? 0}']);
    if (v == null) return;
    final n = int.tryParse(v[0]);
    if (n == null || n < 0) return say('Enter a valid number.');
    await prefs.setInt('ai_limit', n);
    setState(() => data = null);
    load();
  }

  Future<void> add() async {
    final school = tab == 1;
    const planKeys = ['name', 'price', 'period_days', 'questions_per_month', 'max_teachers', 'max_books'];
    final keys = school ? ['name', 'phone', 'username', 'password'] : planKeys;
    final v = await ask(context, school ? 'New school' : 'New plan', school
        ? ['School name', 'Phone', 'Admin username', 'Temporary password']
        : ['Name', 'Price (PKR)', 'Days', 'Questions/month (0 = no limit)', 'Max teachers (0 = no limit)', 'Max books (0 = no limit)']);
    if (v != null) send(school ? 'owner/schools/new/' : 'owner/plans/new/', {for (var i = 0; i < keys.length; i++) keys[i]: v[i]});
  }

  Future<void> planMenu(Map p) async {
    final toggle = p['is_active'] ? 'Deactivate plan' : 'Activate plan';
    final a = await showModalBottomSheet<String>(
        context: context,
        builder: (c) => SafeArea(child: Column(mainAxisSize: MainAxisSize.min, children: [
              for (final x in ['Edit', toggle]) ListTile(title: Text(x), onTap: () => Navigator.pop(c, x)),
            ])));
    if (!mounted || a == null) return;
    if (a == 'Edit') return editPlan(p);
    send('owner/plans/${p['id']}/', {'is_active': !p['is_active']});
  }

  Future<void> editPlan(Map p) async {
    const f = ['price', 'period_days', 'questions_per_month', 'max_teachers', 'max_books'];
    final v = await ask(context, p['name'], ['Price (PKR)', 'Days', 'Questions/month (0 = no limit)', 'Max teachers', 'Max books'],
        [for (final k in f) '${p[k]}']);
    if (v != null) send('owner/plans/${p['id']}/', {for (var i = 0; i < f.length; i++) f[i]: v[i]});
  }

  Widget card(String title, String sub, [VoidCallback? tap]) =>
      Card(child: ListTile(title: Text(title), subtitle: sub.isEmpty ? null : Text(sub), onTap: tap));

  List<Widget> rows(Map<String, dynamic> d) {
    if (tab == 0) {
      return [
        for (final s in d['over'] ?? [])
          Card(color: Colors.red.shade50, child: ListTile(
              leading: const Icon(Icons.warning, color: Colors.red),
              title: Text(s['school']),
              subtitle: Text('AI cost this month Rs ${s['cost_pkr']} is over your limit'))),
        card('AI cost alert', 'Limit: Rs ${prefs.getInt('ai_limit') ?? 0} per school (0 = off)', setLimit),
        card('Server health', 'Storage, failed requests, keys',
            () => Navigator.push(context, MaterialPageRoute(builder: (_) => const Health()))),
        card('Payments & subscriptions', 'Expiring, history, chart, export, referrals',
            () => Navigator.push(context, MaterialPageRoute(builder: (_) => const Money()))),
        card('Global books', 'Upload books for all schools',
            () => Navigator.push(context, MaterialPageRoute(builder: (_) => const Books()))),
        card('Rs ${d['revenue_month']}', 'Revenue this month'),
        card('Rs ${d['revenue_total']}', 'Total revenue'),
        card('${d['schools']} schools', '${d['users']} users, ${d['with_key']} with their own Gemini key'),
        for (final r in d['recent']) card(r['school'], '${r['plan']}  Rs ${r['amount']}  ${r['date']}'),
      ];
    }
    if (tab == 1) {
      return [
        SwitchListTile(
            title: const Text('Inactive only (30 days)'),
            value: onlyInactive,
            onChanged: (v) { setState(() { onlyInactive = v; data = null; page = 1; q = ''; }); load(); }),
        for (final s in d['items'])
          card(s['name'], '${s['blocked'] ? 'BLOCKED  •  ' : ''}${s['plan']} ${s['expires']}${s['has_key'] ? '  • own key' : ''}', () => schoolMenu(s)),
        Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
          TextButton(onPressed: page > 1 ? () { page--; load(); } : null, child: const Text('Previous')),
          TextButton(onPressed: d['more'] == true ? () { page++; load(); } : null, child: const Text('Next')),
        ]),
      ];
    }
    if (tab == 3) {
      final m = d['month'], t = d['total'];
      return [
        card('This month: Rs ${m['cost_pkr']}', '${m['calls']} calls, ${m['total_tokens']} tokens'),
        card('Total: Rs ${t['cost_pkr']}', '${t['calls']} calls, ${t['total_tokens']} tokens'),
        for (final s in d['schools']) card(s['school'], 'This month Rs ${s['cost_pkr']}, ${s['calls']} calls'),
      ];
    }
    return [
      for (final p in d['items'])
        card('${p['name']}  Rs ${p['price']}${p['is_active'] ? '' : '  (inactive)'}', '${p['period_days']} days, ${p['questions_per_month']} questions/month', () => planMenu(p)),
    ];
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(['Dashboard', 'Schools', 'Plans', 'AI Cost'][tab]), actions: [
          if (tab == 0) IconButton(onPressed: notify, icon: const Icon(Icons.campaign)),
          IconButton(onPressed: load, icon: const Icon(Icons.refresh)),
          IconButton(onPressed: logout, icon: const Icon(Icons.logout)),
        ]),
        floatingActionButton: tab == 1 || tab == 2 ? FloatingActionButton(onPressed: add, child: const Icon(Icons.add)) : null,
        body: Column(children: [
          if (tab == 1 && !onlyInactive)
            Padding(padding: const EdgeInsets.all(8), child: TextField(
                decoration: const InputDecoration(hintText: 'Search schools', prefixIcon: Icon(Icons.search)),
                onSubmitted: (t) { q = t.trim(); page = 1; load(); })),
          Expanded(
              child: error != null
                  ? Center(child: Text(error!))
                  : data == null
                      ? const Center(child: CircularProgressIndicator())
                      : RefreshIndicator(onRefresh: load, child: ListView(padding: const EdgeInsets.all(8), children: rows(data!)))),
        ]),
        bottomNavigationBar: NavigationBar(
          selectedIndex: tab,
          onDestinationSelected: (i) { setState(() { tab = i; data = null; page = 1; q = ''; }); load(); },
          destinations: const [
            NavigationDestination(icon: Icon(Icons.dashboard), label: 'Dashboard'),
            NavigationDestination(icon: Icon(Icons.school), label: 'Schools'),
            NavigationDestination(icon: Icon(Icons.sell), label: 'Plans'),
            NavigationDestination(icon: Icon(Icons.auto_awesome), label: 'AI'),
          ],
        ),
      );
}

class Users extends StatefulWidget {
  const Users(this.school, {super.key});
  final Map school;
  @override
  State<Users> createState() => _UsersState();
}

class _UsersState extends State<Users> {
  List? items;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    try {
      final d = await api('owner/schools/${widget.school['id']}/users/');
      if (mounted) setState(() => items = d['items']);
    } catch (e) {
      say(e);
    }
  }

  Future<void> act(Map u, String a) async {
    final reset = a == 'password';
    final v = await ask(context, reset ? '${u['username']}: new password' : '${u['username']}: are you sure?', reset ? ['New password'] : []);
    if (v == null) return;
    try {
      await api('owner/users/${u['id']}/$a/', reset ? {'password': v[0]} : {'block': u['active']});
      say('Done.');
      load();
    } catch (e) {
      say(e);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(widget.school['name'])),
        body: items == null
            ? const Center(child: CircularProgressIndicator())
            : ListView(children: [
                for (final u in items!)
                  ListTile(
                    title: Text(u['username']),
                    subtitle: Text('${u['role']}${u['active'] ? '' : '  • BLOCKED'}${u['staff'] ? '  • staff' : ''}'),
                    trailing: u['staff']
                        ? null
                        : PopupMenuButton<String>(
                            onSelected: (a) => act(u, a),
                            itemBuilder: (_) => [
                                  PopupMenuItem(value: 'block', child: Text(u['active'] ? 'Block' : 'Unblock')),
                                  const PopupMenuItem(value: 'password', child: Text('Reset password')),
                                ]),
                  ),
              ]),
      );
}
