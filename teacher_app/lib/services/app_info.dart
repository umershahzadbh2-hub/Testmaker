import '../app_version.dart';

/// Server ke app-info ka nateeja: kam az kam build, update link, madad ka text/contact.
class AppInfo {
  const AppInfo({
    this.minBuild = 1,
    this.latestBuild = 1,
    this.updateUrl = '',
    this.updateMessage = '',
    this.supportText = '',
    this.supportPhone = '',
    this.supportEmail = '',
  });

  final int minBuild;
  final int latestBuild;
  final String updateUrl;
  final String updateMessage;
  final String supportText;
  final String supportPhone;
  final String supportEmail;

  /// Is app ka build kam az kam build se purana hai: update ke baghair chalne nahi dena.
  bool get mustUpdate => kAppBuild < minBuild;

  /// Naya version maujood hai (zaroori nahi).
  bool get canUpdate => kAppBuild < latestBuild;

  bool get hasSupport => supportText.isNotEmpty || supportPhone.isNotEmpty || supportEmail.isNotEmpty;

  static int _i(dynamic v, int d) => v is num ? v.toInt() : (int.tryParse('$v') ?? d);
  static String _s(dynamic v) => v is String ? v : '';

  factory AppInfo.fromJson(Map<String, dynamic> j) {
    final a = (j['app'] is Map) ? Map<String, dynamic>.from(j['app'] as Map) : <String, dynamic>{};
    final s = (j['support'] is Map) ? Map<String, dynamic>.from(j['support'] as Map) : <String, dynamic>{};
    return AppInfo(
      minBuild: _i(a['min_build'], 1),
      latestBuild: _i(a['latest_build'], 1),
      updateUrl: _s(a['update_url']),
      updateMessage: _s(a['update_message']),
      supportText: _s(s['text']),
      supportPhone: _s(s['phone']),
      supportEmail: _s(s['email']),
    );
  }
}
