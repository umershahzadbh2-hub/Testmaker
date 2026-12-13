import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:pdf/pdf.dart';
import 'package:printing/printing.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../format.dart';
import '../theme.dart';
import '../widgets.dart';

/// Server ka HTML print page (Urdu paper, award list) WebView mein: Nastaleeq sahi dikhta hai.
/// Print / PDF share AppBar se (WebView ka window.print() Android par kaam nahi karta, isliye hum sambhalte hain).
class PrintPageScreen extends StatefulWidget {
  const PrintPageScreen({super.key, required this.url, required this.title});
  final String url;
  final String title;

  @override
  State<PrintPageScreen> createState() => _PrintPageScreenState();
}

class _PrintPageScreenState extends State<PrintPageScreen> {
  late final WebViewController _c;
  late final String _origin;
  bool _loaded = false;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    final uri = Uri.parse(widget.url);
    _origin = uri.origin;
    _c = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setBackgroundColor(Colors.white)
      ..addJavaScriptChannel('AppPrint', onMessageReceived: (_) => _print())
      ..setNavigationDelegate(NavigationDelegate(
        onNavigationRequest: (r) => Uri.tryParse(r.url)?.origin == _origin ? NavigationDecision.navigate : NavigationDecision.prevent,
        onPageFinished: (_) {
          _c.runJavaScript('window.print = function(){ AppPrint.postMessage("print"); };');
          if (mounted) setState(() => _loaded = true);
        },
        onWebResourceError: (e) {
          if (e.isForMainFrame != true) return;
          if (mounted) setState(() => _error = 'Page nahi khul saka. Net check karein aur dobara koshish karein.');
        },
      ))
      ..loadRequest(uri);
  }

  Future<String> _html() async {
    final r = await _c.runJavaScriptReturningResult('document.documentElement.outerHTML');
    var h = r.toString();
    if (h.startsWith('"')) {
      try {
        h = jsonDecode(h) as String;
      } catch (_) {}
    }
    return '<!doctype html>$h';
  }

  void _snack(String m) {
    if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));
  }

  Future<void> _print() async {
    if (_busy || !_loaded) return;
    setState(() => _busy = true);
    try {
      final html = await _html();
      await Printing.layoutPdf(
        name: widget.title,
        onLayout: (format) => Printing.convertHtml(format: format, html: html, baseUrl: _origin),
      );
    } catch (_) {
      _snack('Print shuru nahi ho saka. Dobara koshish karein.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _share() async {
    if (_busy || !_loaded) return;
    setState(() => _busy = true);
    try {
      final html = await _html();
      final bytes = await Printing.convertHtml(format: PdfPageFormat.a4, html: html, baseUrl: _origin);
      final safe = widget.title.replaceAll(RegExp(r'[^A-Za-z0-9_-]+'), '_');
      await Printing.sharePdf(bytes: bytes, filename: '${safe.isEmpty ? 'paper' : safe}.pdf');
    } catch (_) {
      _snack('PDF nahi ban saka. Dobara koshish karein.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.title, maxLines: 1, overflow: TextOverflow.ellipsis),
        actions: [
          IconButton(tooltip: 'Print', onPressed: (_loaded && !_busy) ? _print : null, icon: const Icon(Icons.print_rounded)),
          IconButton(tooltip: 'PDF share', onPressed: (_loaded && !_busy) ? _share : null, icon: const Icon(Icons.ios_share_rounded)),
        ],
      ),
      body: _error != null
          ? ErrorState(message: _error!, onRetry: () {
              setState(() {
                _error = null;
                _loaded = false;
              });
              _c.loadRequest(Uri.parse(widget.url));
            })
          : Stack(
              children: [
                WebViewWidget(controller: _c),
                if (!_loaded || _busy) const Positioned(top: 0, left: 0, right: 0, child: LinearProgressIndicator(minHeight: 4, color: AppColors.orange)),
              ],
            ),
    );
  }
}
