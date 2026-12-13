import 'package:flutter/material.dart';

import '../theme.dart';

/// Privacy policy (app ke andar). Play Store ke liye public link T15 mein.
class PrivacyScreen extends StatelessWidget {
  const PrivacyScreen({super.key});

  static const _sections = <(String, String)>[
    ('Kya jama hota hai',
        'Aap ka username, naam, school ki maloomat (naam, pata, phone, logo), aap ki upload ki hui kitabon ki PDF, '
            'banaye gaye sawal aur papers. Notification ke liye phone ka Firebase token.'),
    ('Kis kaam aata hai',
        'Sirf aap ke school ke liye sawal aur paper banane ke kaam. Kitab ke hisse AI service ko sawal banane ke liye '
            'bheje jate hain; AI sirf sawal banata hai, number aap khud dete hain.'),
    ('Kaun dekh sakta hai',
        'Aap ke school ke log (school admin sab, teacher apne papers). Doosre school ko kuch nazar nahi aata. '
            'Maloomat kisi ko bechi nahi jati.'),
    ('Notification',
        'Notification mein sirf kitab ka naam aur sawal ki ginti hoti hai. Aap kabhi bhi phone ki settings se band kar sakte hain.'),
    ('Delete karna',
        'Account tab > "Account delete karein". Teacher ka zaati data (username, naam, password, notification token) saaf hota hai; '
            'school ki kitabein, sawal aur papers school ke paas rehte hain. Akela school admin delete kare to poora school '
            '(teachers, kitabein, sawal, papers, logo) hamesha ke liye mit jata hai.'),
    ('Rabta', 'Sawal ho to apne school admin ya app ke developer se rabta karein.'),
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
