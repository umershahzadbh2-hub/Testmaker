import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import 'books.dart';
import 'health.dart';
import 'money.dart';
import 'theme.dart';
import 'widgets.dart';

late SharedPreferences prefs;
final nav = GlobalKey<NavigatorState>();
final msg = GlobalKey<ScaffoldMessengerState>();

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  prefs = await SharedPreferences.getInstance();
  runApp(MaterialApp(
      title: 'Test Maker Admin', debugShowCheckedModeBanner: false, theme: buildTheme(), navigatorKey: nav, scaffoldMessengerKey: msg,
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
  final number = RegExp(r'page|days|price|amount|max |month|limit', caseSensitive: false);
  return showDialog<List<String>>(
      context: c,
      builder: (c) => AlertDialog(
            scrollable: true,
            title: Text(title),
            content: Column(mainAxisSize: MainAxisSize.min, children: [
              for (var i = 0; i < labels.length; i++)
                Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: TextField(
                        controller: ctl[i],
                        autocorrect: !labels[i].contains('key'),
                        keyboardType: labels[i] == 'Message'
                            ? TextInputType.multiline
                            : number.hasMatch(labels[i]) ? TextInputType.number : TextInputType.text,
                        maxLines: labels[i] == 'Message' ? 4 : 1,
                        decoration: InputDecoration(labelText: labels[i]))),
            ]),
            actions: [
              TextButton(onPressed: () => Navigator.pop(c), child: const Text('Cancel')),
              FilledButton(
                  onPressed: () => Navigator.pop(c, [for (final t in ctl) t.text.trim()]), child: const Text('Save')),
            ],
          ));
}

/// Haan / Nahi wala dialog.
Future<bool> confirm(BuildContext c, String title, {String? message, String action = 'Confirm', bool danger = false}) async {
  final ok = await showDialog<bool>(
      context: c,
      builder: (c) => AlertDialog(
            scrollable: true,
            title: Text(title),
            content: message == null ? null : Text(message),
            actions: [
              TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancel')),
              FilledButton(
                  style: danger ? FilledButton.styleFrom(backgroundColor: AppColors.danger) : null,
                  onPressed: () => Navigator.pop(c, true),
                  child: Text(action)),
            ],
          ));
  return ok == true;
}

class Login extends StatefulWidget {
  const Login({super.key});
  @override
  State<Login> createState() => _LoginState();
}

class _LoginState extends State<Login> {
  final server = TextEditingController(text: prefs.getString('server') ?? 'https://');
  final user = TextEditingController(), pass = TextEditingController();
  bool busy = false, hide = true;

  Future<void> submit() async {
    if (busy) return;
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
        body: Container(
          decoration: const BoxDecoration(gradient: kGradient),
          child: SafeArea(
            child: Center(
              child: SingleChildScrollView(
                padding: const EdgeInsets.all(24),
                child: Column(children: [
                  Container(
                    width: 84,
                    height: 84,
                    decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(24)),
                    child: const Icon(Icons.school_rounded, size: 46, color: AppColors.navy),
                  ),
                  const SizedBox(height: 16),
                  const Text('Test Maker', style: TextStyle(color: Colors.white, fontSize: 28, fontWeight: FontWeight.w800)),
                  const Text('Admin panel', style: TextStyle(color: Colors.white70, fontSize: 15)),
                  const SizedBox(height: 28),
                  Container(
                    constraints: const BoxConstraints(maxWidth: 420),
                    padding: const EdgeInsets.all(20),
                    decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(24)),
                    child: AutofillGroup(
                      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                        const Text('Sign in', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
                        const SizedBox(height: 16),
                        TextField(
                            controller: server,
                            keyboardType: TextInputType.url,
                            autocorrect: false,
                            textInputAction: TextInputAction.next,
                            decoration: const InputDecoration(
                                labelText: 'Server address', prefixIcon: Icon(Icons.dns_outlined))),
                        const SizedBox(height: 12),
                        TextField(
                            controller: user,
                            autocorrect: false,
                            autofillHints: const [AutofillHints.username],
                            textInputAction: TextInputAction.next,
                            decoration: const InputDecoration(labelText: 'Username', prefixIcon: Icon(Icons.person_outline))),
                        const SizedBox(height: 12),
                        TextField(
                            controller: pass,
                            obscureText: hide,
                            autofillHints: const [AutofillHints.password],
                            onSubmitted: (_) => submit(),
                            decoration: InputDecoration(
                                labelText: 'Password',
                                prefixIcon: const Icon(Icons.lock_outline),
                                suffixIcon: IconButton(
                                    onPressed: () => setState(() => hide = !hide),
                                    icon: Icon(hide ? Icons.visibility_outlined : Icons.visibility_off_outlined)))),
                        const SizedBox(height: 20),
                        FilledButton(
                            onPressed: busy ? null : submit,
                            child: busy
                                ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5))
                                : const Text('Login')),
                      ]),
                    ),
                  ),
                ]),
              ),
            ),
          ),
        ),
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
        builder: (c) {
          Widget item(IconData icon, String x, {bool danger = false}) =>
              SheetAction(icon, x, danger: danger, onTap: () => Navigator.pop(c, x));
          return SafeArea(
            child: ConstrainedBox(
              constraints: BoxConstraints(maxHeight: MediaQuery.of(c).size.height * 0.8),
              child: ListView(shrinkWrap: true, children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(s['name'], style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
                    const SizedBox(height: 4),
                    Text('${s['phone']} ${s['address']}', style: const TextStyle(color: AppColors.muted)),
                    const SizedBox(height: 10),
                    Wrap(spacing: 6, runSpacing: 6, children: [
                      Badge2('${s['teachers']} users'),
                      Badge2('${s['books']} books'),
                      Badge2('${s['questions_month']} questions this month'),
                      Badge2(s['has_key'] ? 'Keys: ${s['key_hint']}' : 'Global key', color: AppColors.ok),
                    ]),
                  ]),
                ),
                const SectionTitle('   Manage'),
                item(Icons.group_outlined, 'Users'),
                item(Icons.workspace_premium_outlined, 'Assign plan'),
                item(Icons.send_outlined, 'Send message'),
                const SectionTitle('   Gemini keys'),
                item(Icons.vpn_key_outlined, 'Add Gemini key'),
                if (s['has_key']) ...[
                  item(Icons.science_outlined, 'Test Gemini keys'),
                  item(Icons.delete_outline, 'Remove one Gemini key'),
                  item(Icons.delete_sweep_outlined, 'Remove all Gemini keys', danger: true),
                ],
                const Divider(),
                item(s['blocked'] ? Icons.check_circle_outline : Icons.block,
                    s['blocked'] ? 'Unblock school' : 'Block school', danger: !s['blocked']),
              ]),
            ),
          );
        });
    if (!mounted || a == null) return;
    if (a == 'Assign plan') return givePlan(s);
    if (a == 'Block school' || a == 'Unblock school') {
      if (await confirm(context, '$a?', message: s['name'], action: a, danger: a == 'Block school')) {
        await send('owner/schools/${s['id']}/block/', {'block': !s['blocked']});
      }
      return;
    }
    if (a == 'Send message') return notify(s['id']);
    if (a == 'Users') {
      await Navigator.push(context, MaterialPageRoute(builder: (_) => Users(s)));
      return;
    }
    if (a == 'Test Gemini keys') {
      try {
        await api('owner/schools/${s['id']}/test-key/', {});
        say('All keys work.');
      } catch (e) {
        say(e);
      }
      return;
    }
    if (a == 'Add Gemini key') {
      final v = await ask(context, a, ['New key']);
      if (v != null && v[0].isNotEmpty) await send('owner/schools/${s['id']}/keys/add/', {'key': v[0]});
      return;
    }
    if (a == 'Remove one Gemini key') {
      final hints = (s['key_hints'] ?? []) as List;
      final i = await showModalBottomSheet<int>(
          context: context,
          builder: (c) => SafeArea(
                child: ListView(shrinkWrap: true, children: [
                  for (var i = 0; i < hints.length; i++)
                    ListTile(title: Text('Key ${i + 1}: ${hints[i]}'), trailing: const Icon(Icons.delete),
                        onTap: () => Navigator.pop(c, i)),
                ]),
              ));
      if (i != null) await send('owner/schools/${s['id']}/keys/remove/', {'index': i});
      return;
    }
    if (await confirm(context, '$a?', message: s['name'], action: 'Remove', danger: true)) {
      await send('owner/schools/${s['id']}/key/', {'key': ''});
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
        builder: (c) => SafeArea(
                child: Column(mainAxisSize: MainAxisSize.min, children: [
              SheetAction(Icons.edit_outlined, 'Edit', onTap: () => Navigator.pop(c, 'Edit')),
              SheetAction(p['is_active'] ? Icons.toggle_off_outlined : Icons.toggle_on_outlined, toggle,
                  onTap: () => Navigator.pop(c, toggle)),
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

  void open(Widget page) => Navigator.push(context, MaterialPageRoute(builder: (_) => page));

  Widget pair(Widget a, Widget b) =>
      Row(children: [Expanded(child: a), const SizedBox(width: 10), Expanded(child: b)]);

  Future<void> askLogout() async {
    if (await confirm(context, 'Log out?', action: 'Log out')) logout();
  }

  List<Widget> rows(Map<String, dynamic> d) {
    if (tab == 0) {
      return [
        for (final s in d['over'] ?? [])
          Tile(
              icon: Icons.warning_amber_rounded,
              color: AppColors.danger,
              title: s['school'],
              subtitle: 'AI cost this month Rs ${s['cost_pkr']} is over your limit'),
        Hero2('Revenue this month', 'Rs ${d['revenue_month']}', 'Total revenue: Rs ${d['revenue_total']}'),
        pair(Stat('Schools', '${d['schools']}', Icons.school_outlined),
            Stat('Users', '${d['users']}', Icons.group_outlined, color: AppColors.ok)),
        Stat('Schools with their own Gemini key', '${d['with_key']}', Icons.vpn_key_outlined, color: AppColors.orange),
        const SectionTitle('Manage'),
        Tile(
            icon: Icons.payments_outlined,
            color: AppColors.ok,
            title: 'Payments & subscriptions',
            subtitle: 'Expiring, history, chart, export, referrals',
            onTap: () => open(const Money())),
        Tile(icon: Icons.menu_book_outlined, title: 'Global books', subtitle: 'Upload books for all schools',
            onTap: () => open(const Books())),
        Tile(icon: Icons.monitor_heart_outlined, color: AppColors.danger, title: 'Server health',
            subtitle: 'Storage, failed requests, keys', onTap: () => open(const Health())),
        Tile(icon: Icons.notifications_active_outlined, color: AppColors.orange, title: 'AI cost alert',
            subtitle: 'Limit: Rs ${prefs.getInt('ai_limit') ?? 0} per school (0 = off)', onTap: setLimit),
        if (d['recent'].isNotEmpty) const SectionTitle('Recent payments'),
        for (final r in d['recent'])
          Tile(
              icon: Icons.receipt_long_outlined,
              title: r['school'],
              subtitle: '${r['plan']}  •  ${r['date']}',
              trailing: Text('Rs ${r['amount']}',
                  style: const TextStyle(color: AppColors.ok, fontWeight: FontWeight.w800))),
      ];
    }
    if (tab == 1) {
      return [
        Align(
          alignment: Alignment.centerLeft,
          child: FilterChip(
              label: const Text('Inactive only (30 days)'),
              selected: onlyInactive,
              onSelected: (v) { setState(() { onlyInactive = v; data = null; page = 1; q = ''; }); load(); }),
        ),
        const SizedBox(height: 8),
        if (d['items'].isEmpty) const Message('No schools found.'),
        for (final s in d['items'])
          Tile(
              icon: Icons.school_outlined,
              color: s['blocked'] ? AppColors.danger : AppColors.navyLight,
              title: s['name'],
              badges: [
                if (s['blocked']) const Badge2('BLOCKED', color: AppColors.danger),
                Badge2('${s['plan']}'),
                if ('${s['expires']}'.isNotEmpty) Badge2('Expires ${s['expires']}', color: AppColors.muted),
                if (s['has_key']) const Badge2('Own key', color: AppColors.ok),
              ],
              onTap: () => schoolMenu(s)),
        if (page > 1 || d['more'] == true)
          Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
            TextButton.icon(
                onPressed: page > 1 ? () { page--; load(); } : null,
                icon: const Icon(Icons.chevron_left_rounded),
                label: const Text('Previous')),
            Text('Page $page', style: const TextStyle(color: AppColors.muted)),
            TextButton.icon(
                onPressed: d['more'] == true ? () { page++; load(); } : null,
                icon: const Icon(Icons.chevron_right_rounded),
                label: const Text('Next')),
          ]),
      ];
    }
    if (tab == 3) {
      final m = d['month'], total = d['total'];
      return [
        Hero2('AI cost this month', 'Rs ${m['cost_pkr']}', '${m['calls']} calls  •  ${m['total_tokens']} tokens'),
        Tile(icon: Icons.history, title: 'Total: Rs ${total['cost_pkr']}',
            subtitle: '${total['calls']} calls  •  ${total['total_tokens']} tokens'),
        const SectionTitle('By school'),
        if (d['schools'].isEmpty) const Message('No AI usage yet.'),
        for (final s in d['schools'])
          Tile(
              icon: Icons.auto_awesome_outlined,
              color: AppColors.orange,
              title: s['school'],
              subtitle: '${s['calls']} calls this month',
              trailing: Text('Rs ${s['cost_pkr']}', style: const TextStyle(fontWeight: FontWeight.w800))),
      ];
    }
    String limit(Object? n) => '$n' == '0' ? 'Unlimited' : '$n';
    return [
      if (d['items'].isEmpty) const Message('No plans yet. Tap + to add one.'),
      for (final p in d['items'])
        Tile(
            icon: Icons.workspace_premium_outlined,
            color: p['is_active'] ? AppColors.orange : AppColors.muted,
            title: '${p['name']}  •  Rs ${p['price']}',
            subtitle: '${p['period_days']} days',
            badges: [
              Badge2('${limit(p['questions_per_month'])} questions/month'),
              Badge2('${limit(p['max_teachers'])} teachers'),
              Badge2('${limit(p['max_books'])} books'),
              if (!p['is_active']) const Badge2('Inactive', color: AppColors.danger),
            ],
            onTap: () => planMenu(p)),
    ];
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(['Dashboard', 'Schools', 'Plans', 'AI Cost'][tab]), actions: [
          if (tab == 0)
            IconButton(onPressed: notify, tooltip: 'Message all schools', icon: const Icon(Icons.campaign_outlined)),
          IconButton(onPressed: load, tooltip: 'Refresh', icon: const Icon(Icons.refresh_rounded)),
          IconButton(onPressed: askLogout, tooltip: 'Log out', icon: const Icon(Icons.logout_rounded)),
        ]),
        floatingActionButton: tab == 1 || tab == 2
            ? FloatingActionButton.extended(
                onPressed: add, icon: const Icon(Icons.add), label: Text(tab == 1 ? 'New school' : 'New plan'))
            : null,
        body: Column(children: [
          if (tab == 1 && !onlyInactive)
            Padding(
                padding: const EdgeInsets.fromLTRB(14, 14, 14, 0),
                child: TextField(
                    textInputAction: TextInputAction.search,
                    decoration: const InputDecoration(hintText: 'Search schools', prefixIcon: Icon(Icons.search)),
                    onSubmitted: (t) { q = t.trim(); page = 1; load(); })),
          Expanded(
              child: error != null
                  ? Message(error!, icon: Icons.cloud_off_outlined, onRetry: load)
                  : data == null
                      ? const Center(child: CircularProgressIndicator())
                      : RefreshIndicator(
                          onRefresh: load,
                          child: ListView(
                              physics: const AlwaysScrollableScrollPhysics(),
                              padding: const EdgeInsets.fromLTRB(14, 14, 14, 90),
                              children: rows(data!)))),
        ]),
        bottomNavigationBar: NavigationBar(
          selectedIndex: tab,
          onDestinationSelected: (i) { setState(() { tab = i; data = null; page = 1; q = ''; onlyInactive = false; }); load(); },
          destinations: const [
            NavigationDestination(icon: Icon(Icons.dashboard_outlined), selectedIcon: Icon(Icons.dashboard_rounded), label: 'Dashboard'),
            NavigationDestination(icon: Icon(Icons.school_outlined), selectedIcon: Icon(Icons.school_rounded), label: 'Schools'),
            NavigationDestination(icon: Icon(Icons.sell_outlined), selectedIcon: Icon(Icons.sell_rounded), label: 'Plans'),
            NavigationDestination(icon: Icon(Icons.auto_awesome_outlined), selectedIcon: Icon(Icons.auto_awesome), label: 'AI'),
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
    var v = <String>[];
    if (reset) {
      final typed = await ask(context, '${u['username']}: new password', ['New password']);
      if (typed == null) return;
      v = typed;
    } else {
      final label = u['active'] ? 'Block' : 'Unblock';
      if (!await confirm(context, '$label user?', message: u['username'], action: label, danger: u['active'])) return;
    }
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
            : items!.isEmpty
                ? const Message('No users yet.')
                : ListView(padding: const EdgeInsets.all(14), children: [
                    for (final u in items!)
                      Tile(
                        icon: Icons.person_outline,
                        color: u['active'] ? AppColors.navyLight : AppColors.danger,
                        title: u['username'],
                        badges: [
                          Badge2('${u['role']}'),
                          if (u['staff']) const Badge2('Staff', color: AppColors.orange),
                          if (!u['active']) const Badge2('BLOCKED', color: AppColors.danger),
                        ],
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
