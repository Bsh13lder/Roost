import '../../api/models.dart';

final _failure = RegExp(
    r"^\s*(It didn't run|Nothing was uploaded|Step \d+ didn't run)",
    caseSensitive: false);

/// A system line that says a step did not run or nothing went through.
bool isFailureLine(Message m) =>
    m.role == 'system' && m.kind == 'notice' && _failure.hasMatch(m.body);

class FoldedFailures {
  const FoldedFailures(this.items, this.counts);

  /// The items with each run of identical failure lines cut to its first.
  final List<Object> items;

  /// How many identical lines a kept one stands for (only where above 1), by message id.
  final Map<String, int> counts;
}

/// Consecutive identical failure lines become one line with a count.
FoldedFailures foldFailureLines(List<Object> items) {
  final out = <Object>[];
  final counts = <String, int>{};
  Message? head;
  for (final item in items) {
    if (item is Message &&
        head != null &&
        isFailureLine(item) &&
        out.isNotEmpty &&
        identical(out.last, head) &&
        item.body.trim() == head.body.trim()) {
      counts[head.id] = (counts[head.id] ?? 1) + 1;
      continue;
    }
    head = item is Message && isFailureLine(item) ? item : null;
    out.add(item);
  }
  return FoldedFailures(List.unmodifiable(out), Map.unmodifiable(counts));
}
