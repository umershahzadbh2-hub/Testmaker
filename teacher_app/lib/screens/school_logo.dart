import 'package:flutter/material.dart';

import '../services/app_state.dart';
import '../theme.dart';

/// School ka logo (Bearer token ke sath download). Na ho ya na khule to school wali icon.
class SchoolLogo extends StatelessWidget {
  const SchoolLogo({super.key, required this.state, this.size = 48});
  final AppState state;
  final double size;

  @override
  Widget build(BuildContext context) {
    final fallback = Container(
      width: size,
      height: size,
      decoration: BoxDecoration(color: const Color(0xFFE8EEF9), borderRadius: BorderRadius.circular(12)),
      child: Icon(Icons.apartment_rounded, color: AppColors.navy, size: size * 0.55),
    );
    final url = state.logoUrl;
    final token = state.token;
    if (url.isEmpty || token == null) return fallback;
    return ClipRRect(
      borderRadius: BorderRadius.circular(12),
      child: Image.network(
        state.api.absolute(url),
        headers: {'Authorization': 'Bearer $token'},
        width: size,
        height: size,
        fit: BoxFit.cover,
        errorBuilder: (_, __, ___) => fallback,
        loadingBuilder: (c, child, p) => p == null ? child : SizedBox(width: size, height: size),
      ),
    );
  }
}
