import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:url_launcher/url_launcher.dart';

import '../l10n.dart';
import '../services/app_state.dart';
import '../theme.dart';
import '../widgets.dart';

class _Faq {
  const _Faq(this.qUr, this.qEn, this.aUr, this.aEn);
  final String qUr, qEn, aUr, aEn;
}

const _faqs = <_Faq>[
  _Faq(
    'Book PDF not uploading?',
    'The book PDF will not upload?',
    'The PDF must be under 50 MB, a genuine PDF and without a password. Only the school admin can upload. If the connection drops, try again.',
    'The PDF must be a real PDF, under 50 MB and without a password. Only the school admin can upload. If the connection drops, try again.',
  ),
  _Faq(
    'Too few or wrong questions?',
    'Why are there fewer or wrong questions?',
    'Fix the chapters first, then select only the part you need. If the free AI quota runs out you will see a message: tap Retry after a while. Check and approve every question yourself in Review.',
    'Fix the chapters first, then choose only the part you need. If the AI quota runs out you will see a message: retry after a while. Always check each question in Review before approving.',
  ),
  _Faq(
    'Why does a request show \"Fail\"?',
    'Why does a request show "Failed"?',
    'A server restart or network problem can stop a request. Tap Retry on the request screen. A retry does not reduce your daily limit.',
    'A server restart or network problem can stop a request. Tap Retry on the request screen. Retry does not use up your daily limit.',
  ),
  _Faq(
    'How do I make an Urdu paper PDF?',
    'How do I print an Urdu paper?',
    'The Urdu paper opens a print page (in Nastaleeq). Use Print or PDF share at the top of that page.',
    'Urdu papers open as a print page (in Nastaleeq). Use Print or PDF share at the top.',
  ),
  _Faq(
    'What works without internet?',
    'What works without internet?',
    'Lists you viewed earlier (books, chapters, papers) and opened paper details are shown. Saved PDFs can be printed or shared from \"My downloads\". Changes (edit, approve, create) need internet.',
    'Lists you opened before (books, chapters, papers) and opened papers still show. Saved PDFs can be printed or shared from My downloads. Changes (edit, approve, create) need internet.',
  ),
  _Faq(
    'Forgot your password?',
    'I forgot my password',
    'The school admin can give you a new temporary password from the Teachers screen. Change it after you log in.',
    'The school admin can set a temporary password from the Teachers screen. Change it after you log in.',
  ),
  _Faq(
    'Not getting the alert when questions are ready?',
    'I do not get question-ready alerts',
    'Allow notifications in Settings > Notifications. On some phones the battery saver closes the app: see the battery help on that screen.',
    'Allow notifications in Settings > Notifications. Some phones stop apps to save battery: see the battery help on that screen.',
  ),
];

/// Madad: kaam ka tareeqa, FAQ, ijazaton ki madad aur support ka rabta.
class HelpScreen extends StatefulWidget {
  const HelpScreen({super.key});

  @override
  State<HelpScreen> createState() => _HelpScreenState();
}

class _HelpScreenState extends State<HelpScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) AppScope.of(context).refreshInfo(); // madad ka taza text
    });
  }

  Future<void> _launch(Uri uri, String copyText) async {
    var ok = false;
    try {
      ok = await launchUrl(uri, mode: LaunchMode.externalApplication);
    } catch (_) {}
    if (!ok) {
      await Clipboard.setData(ClipboardData(text: copyText));
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tr('Copy ho gaya: $copyText', 'Copied: $copyText'))));
      }
    }
  }

  Widget _step(int n, IconData icon, String ur, String en) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        children: [
          CircleAvatar(radius: 14, backgroundColor: AppColors.navy, child: Text('$n', style: const TextStyle(color: Colors.white, fontSize: 13))),
          const SizedBox(width: 12),
          Icon(icon, size: 20, color: AppColors.orange),
          const SizedBox(width: 8),
          Expanded(child: Text(tr(ur, en))),
        ],
      ),
    );
  }

  Widget _perm(IconData icon, String ur, String en) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, size: 20, color: AppColors.navy),
          const SizedBox(width: 10),
          Expanded(child: Text(tr(ur, en), style: const TextStyle(height: 1.35))),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final info = AppScope.of(context).info;
    final h = Theme.of(context).textTheme.titleMedium;
    return Scaffold(
      appBar: AppBar(title: Text(tr('Madad aur FAQ', 'Help and FAQ'))),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text(tr('Kaam ka tareeqa', 'How it works'), style: h),
          const SizedBox(height: 8),
          AppCard(
            child: Column(
              children: [
                _step(1, Icons.upload_file_rounded, 'Upload a book PDF (school admin)', 'Upload the book PDF (school admin)'),
                _step(2, Icons.list_alt_rounded, 'Fix chapters or auto-detect', 'Fix chapters or use auto-detect'),
                _step(3, Icons.auto_awesome_rounded, 'Generate questions (AI)', 'Generate questions (AI)'),
                _step(4, Icons.rate_review_rounded, 'Review: edit and approve', 'Review: edit and approve'),
                _step(5, Icons.description_rounded, 'Make paper', 'Build the paper'),
                _step(6, Icons.print_rounded, 'Print, PDF, answer key, award list', 'Print, PDF, answer key, award list'),
              ],
            ),
          ),
          const SizedBox(height: 8),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 4),
            child: Text(
              tr('AI sirf sawal banata hai. Marking aap khud karte hain.', 'The AI only writes questions. You do the marking yourself.'),
              style: const TextStyle(color: AppColors.muted, fontSize: 12),
            ),
          ),
          const SizedBox(height: 20),
          Text(tr('Aam sawal', 'Common questions'), style: h),
          const SizedBox(height: 8),
          for (final f in _faqs) ...[
            AppCard(
              padding: EdgeInsets.zero,
              child: Theme(
                data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
                child: ExpansionTile(
                  tilePadding: const EdgeInsets.symmetric(horizontal: 16),
                  childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
                  expandedCrossAxisAlignment: CrossAxisAlignment.start,
                  title: Text(tr(f.qUr, f.qEn), style: const TextStyle(fontWeight: FontWeight.w600)),
                  children: [Text(tr(f.aUr, f.aEn), style: const TextStyle(height: 1.4, color: AppColors.text))],
                ),
              ),
            ),
            const SizedBox(height: 8),
          ],
          const SizedBox(height: 12),
          Text(tr('Ijazatein (permissions)', 'Permissions'), style: h),
          const SizedBox(height: 8),
          AppCard(
            child: Column(
              children: [
                _perm(Icons.notifications_rounded, 'Notifications: an alert when questions are ready. Android 13+ asks for permission. Turn it on or off in Settings > Notifications.',
                    'Notifications: alert when your questions are ready. Android 13+ asks for permission. Turn it on or off in Settings > Notifications.'),
                _perm(Icons.folder_open_rounded, 'Files: your phone\'s own file picker opens to choose a PDF, no special permission needed.',
                    'Files: the phone\'s own picker opens to choose a PDF; no special permission is needed.'),
                _perm(Icons.wifi_rounded, 'Internet: needed for uploading, generating questions and making papers.',
                    'Internet: needed for uploading, generating questions and papers.'),
              ],
            ),
          ),
          const SizedBox(height: 20),
          Text(tr('Rabta', 'Contact support'), style: h),
          const SizedBox(height: 8),
          AppCard(
            child: info.hasSupport
                ? Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      if (info.supportText.isNotEmpty) Text(info.supportText, style: const TextStyle(height: 1.4)),
                      if (info.supportPhone.isNotEmpty)
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: const Icon(Icons.call_rounded, color: AppColors.navy),
                          title: Text(info.supportPhone),
                          onTap: () => _launch(Uri(scheme: 'tel', path: info.supportPhone), info.supportPhone),
                        ),
                      if (info.supportEmail.isNotEmpty)
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: const Icon(Icons.email_outlined, color: AppColors.navy),
                          title: Text(info.supportEmail),
                          onTap: () => _launch(Uri(scheme: 'mailto', path: info.supportEmail), info.supportEmail),
                        ),
                    ],
                  )
                : Text(tr('Madad ke liye apne school admin se rabta karein.', 'For help, please contact your school admin.'),
                    style: const TextStyle(height: 1.4)),
          ),
          const SizedBox(height: 16),
        ],
      ),
    );
  }
}
