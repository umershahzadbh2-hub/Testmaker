import 'format.dart';

class Subject {
  Subject({required this.id, required this.name, this.nQuestions = 0});
  final int id;
  final String name;
  final int nQuestions;

  factory Subject.fromJson(Map<String, dynamic> j) =>
      Subject(id: asInt(j['id']), name: (j['name'] as String?) ?? '', nQuestions: asInt(j['n_questions']));
}

class JobBrief {
  JobBrief({required this.id, required this.bookTitle, required this.status, required this.percent, required this.message});
  final int id;
  final String bookTitle;
  final String status;
  final int percent;
  final String message;

  factory JobBrief.fromJson(Map<String, dynamic> j) {
    final book = (j['book'] as Map?) ?? const {};
    return JobBrief(
      id: asInt(j['id']),
      bookTitle: (book['title'] as String?) ?? '',
      status: (j['status'] as String?) ?? '',
      percent: asInt(j['percent']),
      message: (j['message'] as String?) ?? '',
    );
  }
}

class Book {
  Book({
    required this.id,
    required this.title,
    required this.subjectId,
    required this.subjectName,
    required this.pageCount,
    required this.uploaded,
    required this.nQuestions,
    required this.nChapters,
    this.nApproved = 0,
    this.nPending = 0,
    this.jobs = const [],
    this.scope = 'school',
    this.source = 'pdf',
    this.className = '',
    this.canEdit,
    this.canDelete,
  });
  final String scope; // global | school | personal
  final String source; // pdf | scan
  final String className;
  final bool? canEdit; // null = purana server
  final bool? canDelete;
  final int id;
  final String title;
  final int subjectId;
  final String subjectName;
  final int pageCount;
  final String uploaded;
  final int nQuestions;
  final int nChapters;
  final int nApproved;
  final int nPending;
  final List<JobBrief> jobs;

  factory Book.fromJson(Map<String, dynamic> j) {
    final subject = (j['subject'] as Map?) ?? const {};
    final jobs = ((j['jobs'] as List?) ?? const [])
        .map((e) => JobBrief.fromJson(Map<String, dynamic>.from(e as Map)))
        .toList();
    return Book(
      id: asInt(j['id']),
      title: (j['title'] as String?) ?? '',
      subjectId: asInt(subject['id']),
      subjectName: (subject['name'] as String?) ?? '',
      pageCount: asInt(j['page_count']),
      uploaded: (j['uploaded'] as String?) ?? '',
      nQuestions: asInt(j['n_questions']),
      nChapters: asInt(j['n_chapters']),
      nApproved: asInt(j['n_approved']),
      nPending: asInt(j['n_pending']),
      jobs: jobs,
      scope: (j['scope'] as String?) ?? 'school',
      source: (j['source'] as String?) ?? 'pdf',
      className: (j['class_name'] as String?) ?? '',
      canEdit: j['can_edit'] as bool?,
      canDelete: j['can_delete'] as bool?,
    );
  }
}

/// Chapter (server ka ya abhi preview/edit mein): naam aur PDF pages ki range.
class ChapterDraft {
  ChapterDraft({this.id, required this.title, required this.start, required this.end});
  final int? id;
  String title;
  int start;
  int end;

  int get pages => end - start + 1;

  factory ChapterDraft.fromJson(Map<String, dynamic> j) => ChapterDraft(
        id: j['id'] == null ? null : asInt(j['id']),
        title: (j['title'] as String?) ?? '',
        start: asInt(j['start_page']),
        end: asInt(j['end_page']),
      );

  Map<String, dynamic> toJson() => {'title': title, 'start_page': start, 'end_page': end};
}

/// Ek generation job ki poori halat (jobs/{id}/ aur jobs/{id}/status/ ka jawab).
class JobInfo {
  JobInfo({
    required this.id,
    required this.bookId,
    required this.bookTitle,
    required this.status,
    required this.percent,
    required this.done,
    required this.total,
    required this.message,
    required this.made,
    required this.canStart,
    required this.canCancel,
    required this.canReview,
    this.totalQuestions = 0,
    this.totalMarks = 0,
    this.counts = const {},
    this.scopeLabels = const [],
    this.quick = false,
  });
  final int id;
  final int bookId;
  final String bookTitle;
  final String status;
  final int percent;
  final int done;
  final int total;
  final String message;
  final int made;
  final bool canStart;
  final bool canCancel;
  final bool canReview;
  final int totalQuestions;
  final int totalMarks;
  final Map<String, int> counts;
  final List<String> scopeLabels;
  final bool quick;

  bool get active => status == 'queued' || status == 'running';
  bool get isDone => status == 'done';
  bool get isFailed => status == 'failed';
  bool get isCancelled => status == 'cancelled';

  /// Poora jawab (job/detail) ya sirf status ka jawab, dono se bana sakte hain.
  factory JobInfo.fromJson(Map<String, dynamic> j, {JobInfo? old}) {
    final book = (j['book'] as Map?) ?? const {};
    final p = (j['params'] as Map?)?.cast<String, dynamic>();
    final counts = <String, int>{};
    ((p?['counts'] as Map?) ?? const {}).forEach((k, v) => counts['$k'] = asInt(v));
    final ranges = ((p?['ranges'] as List?) ?? const [])
        .map((r) => (r as Map)['title'] as String? ?? '')
        .where((t) => t.isNotEmpty)
        .toList();
    return JobInfo(
      id: j['id'] == null ? (old?.id ?? 0) : asInt(j['id']),
      bookId: book['id'] == null ? (old?.bookId ?? 0) : asInt(book['id']),
      bookTitle: (book['title'] as String?) ?? old?.bookTitle ?? '',
      status: (j['status'] as String?) ?? old?.status ?? '',
      percent: asInt(j['percent']),
      done: asInt(j['done']),
      total: asInt(j['total']),
      message: (j['message'] as String?) ?? '',
      made: asInt(j['made']),
      canStart: j['can_start'] == true,
      canCancel: j['can_cancel'] == true,
      canReview: j['can_review'] == true,
      totalQuestions: p == null ? (old?.totalQuestions ?? 0) : asInt(p['total_questions']),
      totalMarks: p == null ? (old?.totalMarks ?? 0) : asInt(p['total_marks']),
      counts: p == null ? (old?.counts ?? const {}) : counts,
      scopeLabels: p == null ? (old?.scopeLabels ?? const []) : ranges,
      quick: j['quick'] == null ? (old?.quick ?? false) : j['quick'] == true,
    );
  }
}

String jobStatusLabel(String s) {
  switch (s) {
    case 'queued':
      return 'Waiting';
    case 'running':
      return 'Running';
    case 'done':
      return 'Done';
    case 'failed':
      return 'Fail';
    case 'cancelled':
      return 'Cancel';
    default:
      return s;
  }
}

/// Review/question bank ka ek sawal.
class Question {
  Question({
    required this.id,
    required this.qtype,
    required this.text,
    required this.options,
    required this.correct,
    required this.answerNote,
    required this.marks,
    required this.difficulty,
    required this.approved,
    required this.sourcePages,
    required this.chapterTitle,
    required this.canEdit,
    required this.owner,
    this.subjectId = 0,
    this.subjectName = '',
  });
  final int subjectId;
  final String subjectName;
  final int id;
  final String qtype; // MCQ / SHORT / LONG
  final String text;
  final Map<String, String> options; // A..D (sirf MCQ)
  final String correct;
  final String answerNote;
  final int marks;
  final String difficulty; // E / M / H
  final bool approved;
  final String sourcePages;
  final String chapterTitle;
  final bool canEdit;
  final String owner;

  bool get isMcq => qtype == 'MCQ';

  factory Question.fromJson(Map<String, dynamic> j) {
    final opts = <String, String>{};
    ((j['options'] as Map?) ?? const {}).forEach((k, v) => opts['$k'] = (v as String?) ?? '');
    final ch = j['chapter'] as Map?;
    final sub = (j['subject'] as Map?) ?? const {};
    return Question(
      subjectId: asInt(sub['id']),
      subjectName: (sub['name'] as String?) ?? '',
      id: asInt(j['id']),
      qtype: (j['qtype'] as String?) ?? 'MCQ',
      text: (j['text'] as String?) ?? '',
      options: opts,
      correct: (j['correct'] as String?) ?? '',
      answerNote: (j['answer_note'] as String?) ?? '',
      marks: asInt(j['marks']),
      difficulty: (j['difficulty'] as String?) ?? 'M',
      approved: j['approved'] == true,
      sourcePages: (j['source_pages'] as String?) ?? '',
      chapterTitle: ch == null ? '' : ((ch['title'] as String?) ?? ''),
      canEdit: j['can_edit'] == true,
      owner: (j['owner'] as String?) ?? '',
    );
  }
}

String qtypeLabel(String t) => t == 'MCQ' ? 'MCQ' : (t == 'SHORT' ? 'Short' : 'Long');
String levelLabel(String l) => l == 'E' ? 'Easy' : (l == 'H' ? 'Hard' : 'Medium');

/// Paper ka ek section (A: MCQ, B: Short, C: Long) aur uske sawal.
class PaperSection {
  PaperSection({required this.code, required this.label, required this.marks, required this.questions});
  final String code;
  final String label;
  final int marks;
  final List<Question> questions;
}

/// Paper (list ke liye sections khali, detail mein bhare hue).
class PaperInfo {
  PaperInfo({
    required this.id,
    required this.title,
    required this.examName,
    required this.className,
    required this.examDate,
    required this.instructions,
    required this.durationMinutes,
    required this.subjectId,
    required this.subjectName,
    required this.nQuestions,
    required this.totalMarks,
    required this.targetMarks,
    required this.differs,
    required this.owner,
    required this.created,
    required this.sections,
  });
  final int id;
  final String title;
  final String examName;
  final String className;
  final String? examDate; // YYYY-MM-DD
  final String instructions;
  final int durationMinutes;
  final int subjectId;
  final String subjectName;
  final int nQuestions;
  final int totalMarks;
  final int? targetMarks;
  final bool differs;
  final String owner;
  final String created;
  final List<PaperSection> sections;

  factory PaperInfo.fromJson(Map<String, dynamic> j) {
    final sub = (j['subject'] as Map?) ?? const {};
    final secs = ((j['sections'] as List?) ?? const []).map((e) {
      final m = Map<String, dynamic>.from(e as Map);
      return PaperSection(
        code: (m['code'] as String?) ?? '',
        label: (m['label'] as String?) ?? '',
        marks: asInt(m['marks']),
        questions: ((m['questions'] as List?) ?? const []).map((q) => Question.fromJson(Map<String, dynamic>.from(q as Map))).toList(),
      );
    }).toList();
    return PaperInfo(
      id: asInt(j['id']),
      title: (j['title'] as String?) ?? '',
      examName: (j['exam_name'] as String?) ?? '',
      className: (j['class_name'] as String?) ?? '',
      examDate: j['exam_date'] as String?,
      instructions: (j['instructions'] as String?) ?? '',
      durationMinutes: asInt(j['duration_minutes']),
      subjectId: asInt(sub['id']),
      subjectName: (sub['name'] as String?) ?? '',
      nQuestions: asInt(j['n_questions']),
      totalMarks: asInt(j['total_marks']),
      targetMarks: j['target_marks'] == null ? null : asInt(j['target_marks']),
      differs: j['differs'] == true,
      owner: (j['owner'] as String?) ?? '',
      created: (j['created'] as String?) ?? '',
      sections: secs,
    );
  }
}
