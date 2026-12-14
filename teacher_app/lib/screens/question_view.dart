import 'package:flutter/material.dart';

import '../format.dart';
import '../models.dart';
import '../theme.dart';
import '../widgets.dart';

/// Text Urdu ho to RTL + Nastaleeq, warna normal.
Widget smartText(String t, {TextStyle? style}) => looksUrdu(t) ? UrduText(t, style: style) : Text(t, style: style);

Widget pill(String label, {Color color = AppColors.navy}) => Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(color: color.withAlpha(28), borderRadius: BorderRadius.circular(8)),
      child: Text(label, style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w600)),
    );

/// Sawal ka poora dikhawa: pills, text, options (sahi jawab hara), jawab/key points.
class QuestionView extends StatelessWidget {
  const QuestionView({super.key, required this.q, this.compact = false});
  final Question q;
  final bool compact;

  Widget _option(String k) {
    final v = q.options[k] ?? '';
    if (v.isEmpty) return const SizedBox.shrink();
    final right = q.correct == k;
    return Container(
      margin: const EdgeInsets.only(top: 6),
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      decoration: BoxDecoration(
        color: right ? const Color(0xFFE6F6EE) : Colors.transparent,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: right ? AppColors.ok : AppColors.line),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('$k.  ', style: TextStyle(fontWeight: FontWeight.w700, color: right ? AppColors.ok : AppColors.muted)),
          Expanded(child: smartText(v)),
          if (right) const Icon(Icons.check_circle_rounded, size: 18, color: AppColors.ok),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final meta = [
      if (q.subjectName.isNotEmpty) q.subjectName,
      if (q.chapterTitle.isNotEmpty) q.chapterTitle,
      if (q.sourcePages.isNotEmpty) 'Pages ${q.sourcePages}',
    ].join('  |  ');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [
            pill(qtypeLabel(q.qtype)),
            pill('${q.marks} marks', color: AppColors.orange),
            pill(levelLabel(q.difficulty), color: AppColors.muted),
            pill(q.approved ? 'Approved' : 'Pending review', color: q.approved ? AppColors.ok : AppColors.orange),
          ],
        ),
        if (meta.isNotEmpty) ...[
          const SizedBox(height: 6),
          Text(meta, maxLines: compact ? 1 : 3, overflow: TextOverflow.ellipsis, style: const TextStyle(color: AppColors.muted, fontSize: 12)),
        ],
        const SizedBox(height: 10),
        if (compact)
          Text(q.text, maxLines: 3, overflow: TextOverflow.ellipsis, textDirection: looksUrdu(q.text) ? TextDirection.rtl : null,
              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w600, color: AppColors.text, fontFamily: looksUrdu(q.text) ? 'Nastaleeq' : null, height: looksUrdu(q.text) ? 1.9 : null))
        else
          smartText(q.text, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w600, color: AppColors.text)),
        if (!compact && q.isMcq) for (final k in const ['A', 'B', 'C', 'D']) _option(k),
        if (!compact && q.answerNote.isNotEmpty) ...[
          const SizedBox(height: 12),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(color: AppColors.bg, borderRadius: BorderRadius.circular(10)),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(q.isMcq ? 'Explanation' : 'Answer / key points', style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                const SizedBox(height: 4),
                smartText(q.answerNote, style: const TextStyle(fontSize: 14)),
              ],
            ),
          ),
        ],
      ],
    );
  }
}
