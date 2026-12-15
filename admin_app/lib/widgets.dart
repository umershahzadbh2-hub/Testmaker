import 'package:flutter/material.dart';
import 'theme.dart';

/// Rang wale halke dabbe mein icon.
class IconBox extends StatelessWidget {
  const IconBox(this.icon, {super.key, this.color = AppColors.navyLight});
  final IconData icon;
  final Color color;
  @override
  Widget build(BuildContext context) => Container(
        width: 44,
        height: 44,
        decoration: BoxDecoration(color: color.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(12)),
        child: Icon(icon, color: color, size: 22),
      );
}

/// List ki aam row: icon, title, tafseel.
class Tile extends StatelessWidget {
  const Tile({super.key, required this.title, this.subtitle, this.icon, this.color = AppColors.navyLight,
      this.trailing, this.badges = const [], this.onTap});
  final String title;
  final String? subtitle;
  final IconData? icon;
  final Color color;
  final Widget? trailing;
  final List<Widget> badges;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Card(
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Row(children: [
              if (icon != null) ...[IconBox(icon!, color: color), const SizedBox(width: 14)],
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(title, style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700)),
                  if (subtitle != null)
                    Padding(
                        padding: const EdgeInsets.only(top: 3),
                        child: Text(subtitle!, style: const TextStyle(fontSize: 13, color: AppColors.muted))),
                  if (badges.isNotEmpty)
                    Padding(padding: const EdgeInsets.only(top: 8), child: Wrap(spacing: 6, runSpacing: 6, children: badges)),
                ]),
              ),
              if (trailing != null) trailing!
              else if (onTap != null) const Icon(Icons.chevron_right_rounded, color: AppColors.muted),
            ]),
          ),
        ),
      );
}

class Badge2 extends StatelessWidget {
  const Badge2(this.text, {super.key, this.color = AppColors.navyLight});
  final String text;
  final Color color;
  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
        decoration: BoxDecoration(color: color.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(20)),
        child: Text(text, style: TextStyle(color: color, fontSize: 11, fontWeight: FontWeight.w700)),
      );
}

class SectionTitle extends StatelessWidget {
  const SectionTitle(this.text, {super.key});
  final String text;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.fromLTRB(2, 10, 2, 10),
        child: Text(text.toUpperCase(),
            style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w800, letterSpacing: 0.8, color: AppColors.muted)),
      );
}

/// Bara number wala card. Row mein do istemal hote hain.
class Stat extends StatelessWidget {
  const Stat(this.label, this.value, this.icon, {super.key, this.color = AppColors.navyLight});
  final String label, value;
  final IconData icon;
  final Color color;
  @override
  Widget build(BuildContext context) => Card(
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            IconBox(icon, color: color),
            const SizedBox(height: 12),
            FittedBox(child: Text(value, style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800))),
            Text(label, style: const TextStyle(fontSize: 12.5, color: AppColors.muted)),
          ]),
        ),
      );
}

/// Neela gradient card: sab se ahem number.
class Hero2 extends StatelessWidget {
  const Hero2(this.label, this.value, this.note, {super.key});
  final String label, value, note;
  @override
  Widget build(BuildContext context) => Container(
        width: double.infinity,
        margin: const EdgeInsets.only(bottom: 10),
        padding: const EdgeInsets.all(20),
        decoration: BoxDecoration(gradient: kGradient, borderRadius: BorderRadius.circular(20)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(label, style: const TextStyle(color: Colors.white70, fontSize: 13)),
          const SizedBox(height: 6),
          FittedBox(
              child: Text(value,
                  style: const TextStyle(color: Colors.white, fontSize: 34, fontWeight: FontWeight.w800))),
          const SizedBox(height: 6),
          Text(note, style: const TextStyle(color: Colors.white70, fontSize: 13)),
        ]),
      );
}

/// Khali list ya error ka paigham (retry button ke saath).
class Message extends StatelessWidget {
  const Message(this.text, {super.key, this.icon = Icons.inbox_outlined, this.onRetry});
  final String text;
  final IconData icon;
  final VoidCallback? onRetry;
  @override
  Widget build(BuildContext context) => Center(
        child: Padding(
          padding: const EdgeInsets.all(32),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Icon(icon, size: 56, color: AppColors.muted),
            const SizedBox(height: 12),
            Text(text, textAlign: TextAlign.center, style: const TextStyle(color: AppColors.muted, fontSize: 15)),
            if (onRetry != null) ...[
              const SizedBox(height: 16),
              FilledButton(onPressed: onRetry, child: const Text('Try again')),
            ],
          ]),
        ),
      );
}

/// Bottom sheet ki ek row.
class SheetAction extends StatelessWidget {
  const SheetAction(this.icon, this.label, {super.key, required this.onTap, this.danger = false});
  final IconData icon;
  final String label;
  final VoidCallback onTap;
  final bool danger;
  @override
  Widget build(BuildContext context) {
    final color = danger ? AppColors.danger : AppColors.text;
    return ListTile(
        leading: Icon(icon, color: color),
        title: Text(label, style: TextStyle(color: color, fontWeight: FontWeight.w600)),
        onTap: onTap);
  }
}
