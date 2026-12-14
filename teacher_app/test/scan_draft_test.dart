import 'package:flutter_test/flutter_test.dart';
import 'package:teacher_app/services/scan_draft.dart';

ScanDraft draft(List<ScanPage> pages) => ScanDraft(bookId: 1, title: 'T', pages: pages);
ScanPage done() => ScanPage(uploaded: true, size: 10);
ScanPage wait([String f = 'a.webp']) => ScanPage(file: f, size: 5);

void main() {
  test('save and load keeps pages', () {
    final d = ScanDraft.fromJson(draft([done(), wait()..sending = true]).toJson());
    expect((d.uploadedCount, d.pendingCount, d.totalBytes), (1, 1, 15));
    expect(d.pages[1].sending, true);
  });

  test('lost reply is counted once', () {
    final d = draft([done(), wait()..sending = true, wait('b.webp')]);
    expect(d.reconcile([10, 7]), false);
    expect((d.uploadedCount, d.pendingCount), (2, 1));
  });

  test('request that never arrived stays pending', () {
    final d = draft([done(), wait()..sending = true]);
    expect(d.reconcile([10]), false);
    expect((d.uploadedCount, d.pendingCount, d.pages[1].sending), (1, 1, false));
  });

  test('server changes rebuild the uploaded part and keep pending pages', () {
    final d = draft([done(), done(), wait()]);
    expect(d.reconcile([11]), true);
    expect((d.uploadedCount, d.pages.length, d.pages.last.file), (1, 2, 'a.webp'));
  });
}
