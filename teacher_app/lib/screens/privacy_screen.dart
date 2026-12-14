import 'package:flutter/material.dart';

import '../theme.dart';

/// Privacy policy (app ke andar). Play Store ke liye public link T15 mein.
class PrivacyScreen extends StatelessWidget {
  const PrivacyScreen({super.key});

  static const _sections = <(String, String)>[
    ('What is collected',
        'Your username, name, school details (name, address, phone, logo), the book PDFs you upload, '
            'the questions and papers made, and the phone Firebase token for notifications.'),
    ('What it is used for',
        'Only for making questions and papers for your school. Parts of the book are sent to the AI service to make questions; '
            'the AI only writes questions, you give the marks yourself.'),
    ('Who can see it',
        'People in your school (the school admin sees everything, teachers see their own papers). Other schools see nothing. '
            'Your information is never sold.'),
    ('Notification',
        'A notification contains only the book name and the number of questions. You can turn it off anytime in phone settings.'),
    ('Deleting',
        'Account tab > "Delete account". A teacher personal data (username, name, password, notification token) is erased; '
            'the school books, questions and papers stay with the school. If the only school admin deletes, the whole school '
            '(teachers, books, questions, papers, logo) is deleted forever.'),
    ('Rabta', 'For questions, contact your school admin or the app developer.'),
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Privacy policy')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          for (final (title, body) in _sections) ...[
            Text(title, style: Theme.of(context).textTheme.titleMedium?.copyWith(color: AppColors.navy)),
            const SizedBox(height: 6),
            Text(body, style: const TextStyle(height: 1.45)),
            const SizedBox(height: 18),
          ],
        ],
      ),
    );
  }
}
