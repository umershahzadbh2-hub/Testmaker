/// Adhoori scan book ka phone wala record (Book Library Step 9). Sirf data aur hisab, koi Flutter nahi
/// (test/scan_draft_test.dart). Qaida: upload ho chuke pages hamesha shuru mein, server ki tarteeb mein.
class ScanPage {
  ScanPage({this.file, this.size = 0, this.uploaded = false, this.sending = false});
  String? file; // draft folder mein file ka naam; null = sirf server par
  int size;
  bool uploaded;
  bool sending; // bheja gaya, jawab abhi nahi mila

  Map<String, dynamic> toJson() => {'file': file, 'size': size, 'uploaded': uploaded, 'sending': sending};

  factory ScanPage.fromJson(Map<String, dynamic> j) => ScanPage(
        file: j['file'] as String?,
        size: (j['size'] as num?)?.toInt() ?? 0,
        uploaded: j['uploaded'] == true,
        sending: j['sending'] == true,
      );
}

class ScanDraft {
  ScanDraft({required this.bookId, required this.title, List<ScanPage>? pages}) : pages = pages ?? [];
  final int bookId;
  String title;
  List<ScanPage> pages;

  int get uploadedCount => pages.takeWhile((p) => p.uploaded).length;
  int get pendingCount => pages.length - uploadedCount;
  int get totalBytes => pages.fold(0, (sum, p) => sum + p.size);

  Map<String, dynamic> toJson() => {'book_id': bookId, 'title': title, 'pages': [for (final p in pages) p.toJson()]};

  factory ScanDraft.fromJson(Map<String, dynamic> j) => ScanDraft(
        bookId: (j['book_id'] as num).toInt(),
        title: (j['title'] as String?) ?? '',
        pages: [for (final e in (j['pages'] as List?) ?? const []) ScanPage.fromJson(Map<String, dynamic>.from(e as Map))],
      );

  /// Server ke pages (size, tarteeb se) se mel karo. true = server wali list nayi banani pari.
  /// force: koi badlav adhoora raha, is liye server ki tarteeb hi sahi maano.
  bool reconcile(List<int> serverSizes, {bool force = false}) {
    final n = serverSizes.length;
    var k = uploadedCount;
    if (k < pages.length && pages[k].sending && n == k + 1) {
      pages[k]
        ..uploaded = true
        ..size = serverSizes[k]; // jawab raaste mein kho gaya tha
      k++;
    }
    for (final p in pages) {
      p.sending = false;
    }
    if (!force && n == k) {
      for (var i = 0; i < n; i++) {
        pages[i].size = serverSizes[i];
      }
      return false;
    }
    final pending = pages.where((p) => !p.uploaded).toList();
    pages = [for (final s in serverSizes) ScanPage(size: s, uploaded: true), ...pending];
    return true;
  }
}
