import 'l10n.dart';
import 'services/api.dart';

String fmtDate(String? iso) {
  final d = DateTime.tryParse(iso ?? '')?.toLocal();
  if (d == null) return '';
  String two(int n) => n.toString().padLeft(2, '0');
  return '${two(d.day)}-${two(d.month)}-${d.year}';
}

String fmtBytes(int b) {
  if (b >= 1024 * 1024) return '${(b / (1024 * 1024)).toStringAsFixed(1)} MB';
  if (b >= 1024) return '${(b / 1024).toStringAsFixed(0)} KB';
  return '$b B';
}

/// Kisi bhi galti ka saaf Roman Urdu message.
String errText(Object e) => e is ApiException ? e.message : tr('Kuch ghalat ho gaya. Dobara koshish karein.');

int asInt(dynamic v) => (v is num) ? v.toInt() : 0;

/// Text zyada tar Urdu/Arabi huroof mein hai? (Nastaleeq + RTL isi par lagta hai.)
bool looksUrdu(String s) {
  var letters = 0, arabic = 0;
  for (final r in s.runes) {
    if (r >= 0x0600 && r <= 0x06FF || r >= 0x0750 && r <= 0x077F || r >= 0xFB50 && r <= 0xFEFF) {
      arabic++;
      letters++;
    } else if ((r >= 0x41 && r <= 0x5A) || (r >= 0x61 && r <= 0x7A)) {
      letters++;
    }
  }
  return letters > 0 && arabic * 2 >= letters;
}
